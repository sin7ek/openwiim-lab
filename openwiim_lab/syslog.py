"""Private, bounded WiiM diagnostic archive handling; no vendor keys bundled."""
import argparse
import asyncio
import gzip
import io
import itertools
import os
import re
import tarfile
import zlib
from pathlib import Path

import httpx

from . import network

MAX_INPUT = 16 * 1024 * 1024
MAX_PLAIN = 64 * 1024 * 1024
MASK_LENGTH = 10240  # Observed period, not a supported vendor format.
STAMP = r"\[(\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})\]"
FIRST = re.compile(STAMP + r".*\[wmrmplayer\].*First Packet\d* recved, samplerate=(\d+), channel=(\d+)")
INIT = re.compile(r"alsa audio init channel=\d+, samplerate=(\d+)")
FORMAT = re.compile(r"Audio Format changed, bytes-persample (\d+), sample rate (\d+)")
DMIX = re.compile(r"updateDmixConf_feedback_ex(?:2)?: sample rate=(\d+)")
END = "alsa audio deinit ++++"

async def fetch_archive(ip, scheme):
    """Fixed download from an already-verified registered private LAN device."""
    ip = network.local_ip(ip)
    if scheme not in ("http", "https"):
        raise ValueError("Invalid protocol.")
    async with httpx.AsyncClient(verify=False, follow_redirects=False, trust_env=False,
                                 timeout=httpx.Timeout(30)) as client:
        async with asyncio.timeout(60):
            async with client.stream("GET", f"{scheme}://{ip}/data/sys.log") as response:
                if response.status_code != 200:
                    raise ValueError(f"Device log download returned HTTP {response.status_code}.")
                if "text/html" in response.headers.get("content-type", "").lower():
                    raise ValueError("Device returned HTML, not a diagnostic archive.")
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_INPUT:
                        raise ValueError("Diagnostic archive exceeds 16 MiB.")
    if not raw:
        raise ValueError("Device returned an empty diagnostic archive.")
    return bytes(raw)

def read_bounded(path, limit):
    with Path(path).open("rb") as f:
        data = f.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("File empty or exceeds size limit.")
    return data

def xor_bytes(raw, mask):
    if len(mask) != MASK_LENGTH:
        raise ValueError("Local diagnostic reference mask has an unexpected length.")
    return bytes(a ^ b for a, b in zip(raw, itertools.cycle(mask)))

def unpack_gzip(raw):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            plain = stream.read(MAX_PLAIN + 1)
        if len(plain) > MAX_PLAIN:
            raise ValueError("Unpacked diagnostic archive exceeds 64 MiB.")
        return plain
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("Diagnostic gzip integrity check failed.") from exc

def archive_member(raw):
    # Pro/Ultra Android-family archives use application.log; Mini uses sys.log.
    # Only regular, explicitly named members are read; nothing is extracted.
    found = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            for index, member in enumerate(tar):
                if index >= 256:
                    raise ValueError("Too many diagnostic archive members.")
                name = member.name.removeprefix("./")
                if name not in ("sys.log", "application.log"):
                    continue
                if name in found or not member.isfile() or not 0 < member.size <= MAX_PLAIN:
                    raise ValueError("Invalid or ambiguous diagnostic log member.")
                with tar.extractfile(member) as f:
                    data = f.read(MAX_PLAIN + 1)
                if len(data) != member.size:
                    raise ValueError("Truncated diagnostic log member.")
                found[name] = data
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ValueError("Invalid diagnostic TAR archive.") from exc
    for name in ("sys.log", "application.log"):
        if name in found:
            return found[name], name
    raise ValueError("No regular sys.log or application.log member in diagnostic archive.")


def tar_log(raw):
    return archive_member(raw)[0]

def is_log(raw):
    # Only accept timestamped device logs, never an arbitrary HTML/API error.
    # Reject binary containers even when a member contains timestamped log lines.
    prefix = raw[:262144]
    return b"\0" not in prefix and bool(re.search(rb"(?m)^(?:\[\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}\]|\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", prefix))

def decode(raw, mask_path=None):
    if not raw or len(raw) > MAX_INPUT:
        raise ValueError("Diagnostic input must be 1 byte to 16 MiB.")
    if is_log(raw):
        return raw, "plain"
    if raw.startswith(b"\x1f\x8b"):
        data, kind = unpack_gzip(raw), "gzip"
    elif raw[257:262] == b"ustar":
        data, kind = raw, "tar"
    else:
        if not mask_path or not Path(mask_path).is_file():
            raise ValueError("Unknown or encoded log. Configure a local reference mask or import a decoded sys.log.")
        mask = read_bounded(mask_path, MASK_LENGTH)
        decoded = xor_bytes(raw, mask)
        if is_log(decoded):
            return decoded, "local-reference/text"
        data = unpack_gzip(decoded)
        kind = "local-reference"
    if is_log(data):
        log = data
    else:
        log, name = archive_member(data)
        if name != "sys.log":
            kind += "/" + name
    if not is_log(log):
        raise ValueError("Decoded diagnostic data is not a recognized timestamped log.")
    return log, kind

def derive_mask(raw, decoded):
    """Calibrate only with the owner's exact matching original/decoded gzip pair."""
    if len(raw) != len(decoded) or len(raw) < 2 * MASK_LENGTH:
        raise ValueError("Reference files must be an exact matching pair of equal size.")
    if not is_log(tar_log(unpack_gzip(decoded))):
        raise ValueError("Reference is not a recognized diagnostic archive.")
    mask = bytes(a ^ b for a,b in zip(raw[:MASK_LENGTH], decoded[:MASK_LENGTH]))
    if xor_bytes(raw, mask) != decoded:
        raise ValueError("Reference files do not match the observed repeated-mask format.")
    return mask

def analyze(log, kind):
    current = None
    pending_deinit = None
    sessions = []
    total = 0
    first_timestamp = last_timestamp = None
    wmrm_lines = 0
    day_last = {}
    def close(end):
        nonlocal current, total, pending_deinit
        if current is None:
            return
        current["end"] = end
        current["closed"] = end is not None
        current["renderer_rate_mismatch"] = any(
            x != current["packet_rate"] for x in current["renderer_rates"])
        current["renderer_10x"] = 10 * current["packet_rate"] in current["renderer_rates"]
        sessions.append(current)
        if len(sessions) > 100:
            sessions.pop(0)
        total += 1
        current = None
        pending_deinit = None
    for line in io.BytesIO(log):
        line = line.decode("utf-8", errors="replace")
        timestamp = re.search(STAMP,line)
        if timestamp:
            stamp = timestamp[1]
            first_timestamp = min(first_timestamp or stamp, stamp)
            last_timestamp = max(last_timestamp or stamp, stamp)
            day = stamp[:5]
            if day in day_last or len(day_last) < 400:
                day_last[day] = max(day_last.get(day, stamp), stamp)
        wmrm_lines += "[wmrmplayer]" in line
        match = FIRST.search(line)
        if match:
            close(pending_deinit)
            current = dict(start=match[1], packet_rate=int(match[2]),
                           channels=int(match[3]), renderer_rates=[], dmix_rates=[],
                           format_rates=[], bytes_per_sample=[], underruns=0,
                           cache_empty=0, cache_resumed=0, alsa_xrun_lines=0, sync_lost_lines=0)
        if current is None:
            continue
        def add(key, value):
            if value not in current[key] and len(current[key]) < 32:
                current[key].append(value)
        if "[wmrmplayer]" in line:
            if m := INIT.search(line):
                pending_deinit = None
                add("renderer_rates", int(m[1]))
            if m := FORMAT.search(line):
                pending_deinit = None
                add("bytes_per_sample", int(m[1]))
                add("format_rates", int(m[2]))
            if m := DMIX.search(line):
                pending_deinit = None
                add("dmix_rates", int(m[1]))
        if "[wmrmplayer]" in line:
            current["alsa_xrun_lines"] += "SND_PCM_STATE_XRUN" in line
            current["sync_lost_lines"] += "WMRMSyncLost" in line
        current["underruns"] += "underrun occurred" in line
        current["cache_empty"] += "Cache empty," in line
        current["cache_resumed"] += "Cache resumed from empty" in line
        if "[wmrmplayer]" in line:
            if "WMRMRender::Stop enter" in line:
                close(timestamp[1] if timestamp else None)
            elif END in line:
                # ALSA deinit can be part of an in-session format change.
                # Keep the session open until restart or an explicit stop.
                pending_deinit = timestamp[1] if timestamp else None
    close(pending_deinit)
    return dict(format=kind, log_bytes=len(log), session_count=total,
                sessions=sessions, first_timestamp=first_timestamp, last_timestamp=last_timestamp, wmrm_lines=wmrm_lines, day_last_timestamps=list(day_last.values()),
                limitations="Log-reported rates, underrun, XRUN and sync-lost lines only; counts are log lines, not unique audible events. Not physical DAC rate, acoustic synchronization or proof of gap-free playback. An unfinished or rotated log can omit events; the final cache-empty event may be normal at stop. No private log lines exported.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("learn-mask", help="Validate your matching reference pair and save a private local mask.")
    p.add_argument("original", type=Path)
    p.add_argument("decoded", type=Path)
    p.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        mask = derive_mask(read_bounded(args.original, MAX_INPUT), read_bounded(args.decoded, MAX_INPUT))
        # Never overwrite and never print mask bytes.
        fd = os.open(args.destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(mask)
        print("Local mask saved; complete reference pair verified.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

if __name__ == "__main__":
    main()
