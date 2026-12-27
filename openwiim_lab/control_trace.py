"""Offline TCP 25012 reassembly and redacted control-window comparison.

No sockets, payload output, decryption, record framing or playback.
"""
import argparse
import itertools
import json
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .transport import ip_transport, packets

PORT = 25012
MAX_CAPTURE = 64 * 1024 * 1024
MAX_SESSIONS = 64
MAX_DIRECTION_BYTES = 1024 * 1024
MAX_INPUTS = 8
MAX_PAIR_REPORTS = 4096
WINDOW = 440
MASK = 0xffffffff


def seq_delta(seq, anchor):
    """Signed distance in TCP's 32-bit sequence space."""
    return ((seq - anchor + 2**31) & MASK) - 2**31


def control_segment(frame):
    item = ip_transport(frame)
    if not item or item[0] != 6:
        return None
    _, key, data, flags = item
    if (key[1] == PORT) == (key[3] == PORT):
        return None
    kind, off = int.from_bytes(frame[12:14], "big"), 14
    while kind in (0x8100, 0x88a8):
        kind, off = int.from_bytes(frame[off+2:off+4], "big"), off+4
    tcp = off + (frame[off] & 15) * 4
    seq = struct.unpack_from("!I", frame, tcp+4)[0]
    if key[3] == PORT:
        return key, "receiver", seq, flags, data
    return (key[2], key[3], key[0], key[1]), "master", seq, flags, data


@dataclass
class Direction:
    syn: int | None = None
    segments: list = field(default_factory=list)
    bytes_seen: int = 0

    def observe(self, seq, flags, data):
        if flags & 2:
            if self.syn is not None and self.syn != seq:
                raise ValueError("Conflicting SYN sequence in one control session.")
            self.syn = seq
        if data:
            self.bytes_seen += len(data)
            if self.bytes_seen > MAX_DIRECTION_BYTES:
                raise ValueError("Control direction exceeds byte limit; filter capture.")
            self.segments.append(((seq + bool(flags & 2)) & MASK, data))

    def reconstruct(self, *, full_prefix=False):
        anchored = self.syn is not None
        if not self.segments:
            return dict(syn_seen=anchored, segments=0, captured_bytes=0,
                        contiguous_prefix_bytes=0, unique_bytes=0,
                        overlap_bytes=0, conflicting_overlap=False,
                        gap_bytes=0, payload_segment_sizes={}, prefix_window_available=False), None
        anchor = (self.syn + 1) & MASK if anchored else self.segments[0][0]
        ordered = sorted(((seq_delta(s, anchor), b) for s, b in self.segments),
                         key=lambda item: item[0])
        origin = 0 if anchored else ordered[0][0]
        end = origin
        island = bytearray()
        island_start = origin
        prefix = None
        unique = overlap = gaps = 0
        conflict = False
        for offset, raw in ordered:
            if offset < origin:
                # A SYN-anchored stream cannot have payload before its SYN.
                conflict = True
                trim = origin-offset
                offset += trim
                raw = raw[trim:]
                if not raw:
                    continue
            if offset > end:
                if prefix is None:
                    prefix = bytes(island)
                gaps += offset-end
                island = bytearray()
                island_start = offset
                end = offset
            shared = min(len(raw), end-offset)
            if shared > 0:
                overlap += shared
                at = offset-island_start
                if island[at:at+shared] != raw[:shared]:
                    conflict = True
            if shared < len(raw):
                extra = raw[max(shared, 0):]
                island.extend(extra)
                end += len(extra)
                unique += len(extra)
        if prefix is None:
            prefix = bytes(island)
        available = len(prefix) >= WINDOW and not conflict
        return dict(syn_seen=anchored, segments=len(self.segments),
                    captured_bytes=self.bytes_seen, contiguous_prefix_bytes=len(prefix),
                    unique_bytes=unique, overlap_bytes=overlap,
                    conflicting_overlap=conflict, gap_bytes=gaps,
                    payload_segment_sizes=dict(Counter(len(b) for _, b in self.segments)),
                    prefix_window_available=available), (prefix if full_prefix else prefix[:WINDOW]) if available else None


@dataclass
class Session:
    receiver: Direction = field(default_factory=Direction)
    master: Direction = field(default_factory=Direction)
    initial_syn: int | None = None
    fin_sides: set = field(default_factory=set)
    reset: bool = False

    @property
    def closed(self):
        return self.reset or len(self.fin_sides) == 2

    def observe(self, direction, seq, flags, data):
        getattr(self, direction).observe(seq, flags, data)
        if flags & 1:
            self.fin_sides.add(direction)
        if flags & 4:
            self.reset = True


def capture(blob, *, full_prefix=False):
    current = {}
    sessions = []
    for _, frame in packets(blob, max_capture=MAX_CAPTURE):
        result = control_segment(frame)
        if result is None:
            continue
        key, direction, seq, flags, data = result
        initial_syn = direction == "receiver" and flags & 2 and not flags & 16
        session = current.get(key)
        new = session is None or (
            initial_syn and (session.closed or session.initial_syn != seq)
        )
        if new:
            if len(sessions) >= MAX_SESSIONS:
                raise ValueError("Too many control sessions; filter capture.")
            session = Session(initial_syn=seq if initial_syn else None)
            current[key] = session
            sessions.append(session)
        session.observe(direction, seq, flags, data)
    reports, windows = [], []
    for idx, session in enumerate(sessions, 1):
        rec, rx = session.receiver.reconstruct(full_prefix=full_prefix)
        mas, tx = session.master.reconstruct(full_prefix=full_prefix)
        name = f"session_{idx}"
        reports.append(dict(session=name, initial_syn_seen=session.initial_syn is not None,
                            reset_seen=session.reset, fin_directions=len(session.fin_sides),
                            receiver=rec, master=mas))
        if tx is not None:
            windows.append((name, rx, tx, rec["syn_seen"] and mas["syn_seen"], mas["syn_seen"]))
    return reports, windows


def block_comparison(a, b):
    equal = [i for i in range(0, WINDOW, 8) if a[i:i+8] == b[i:i+8]]
    prefix = 0
    for x, y in zip(a, b):
        if x != y:
            break
        prefix += 1
    return dict(equal_master_window=a == b, common_prefix_bytes=prefix,
                equal_aligned_8byte_blocks=len(equal), total_8byte_blocks=WINDOW//8,
                equal_block_offsets=equal)


def analyze(blobs):
    captures, windows = [], []
    for i, blob in enumerate(blobs, 1):
        if i > MAX_INPUTS:
            raise ValueError("Supply 1–8 captures.")
        label = f"capture_{i}"
        report, candidates = capture(blob)
        captures.append(dict(capture=label, sessions=report))
        windows.extend((label, *w) for w in candidates)
    if not captures:
        raise ValueError("Supply 1–8 captures.")
    comparisons, identical_master_windows, near_receiver_windows = [], [], []
    truncated = False
    for (ca, sa, ra, ta, aa, ma), (cb, sb, rb, tb, ab, mb) in itertools.combinations(windows, 2):
        if ca == cb:
            continue
        if len(comparisons)+len(identical_master_windows)+len(near_receiver_windows) >= MAX_PAIR_REPORTS:
            truncated = True
            break
        if ta == tb:
            identical_master_windows.append(dict(captures=[ca, cb], sessions=[sa, sb],
                both_master_directions_syn_anchored=ma and mb,
                both_receiver_windows_available=ra is not None and rb is not None))
        if ra is None or rb is None:
            continue
        if ra != rb:
            if aa and ab:
                offsets = [i for i in range(0, WINDOW, 8) if ra[i:i+8] != rb[i:i+8]]
                if len(offsets) == 1:
                    near_receiver_windows.append(dict(captures=[ca, cb], sessions=[sa, sb],
                        different_receiver_block_offsets=offsets, **block_comparison(ta, tb)))
            continue
        comparisons.append(dict(captures=[ca, cb], sessions=[sa, sb],
                                both_directions_syn_anchored=aa and ab,
                                equal_receiver_window=True, **block_comparison(ta, tb)))
    return dict(window_bytes=WINDOW, captures=captures, comparisons=comparisons, identical_master_windows=identical_master_windows,
                near_receiver_windows=near_receiver_windows, pair_reports_truncated=truncated,
                limitations=[
                    "Classic Ethernet IPv4 PCAP only; TCP 25012 only.",
                    "440 bytes is an observed candidate window, not a decoded record length.",
                    "Without a captured SYN, a window starts at the earliest observed payload, not necessarily the stream start.",
                    "Differential comparisons require equal receiver windows; identical master-window matches may lack receiver data. Neither establishes identity or equivalent configuration.",
                    "Near matches require both directions SYN-anchored and exactly one differing aligned receiver block; correlation is not a field identification.",
                    "Conflicting overlaps suppress comparisons; gaps are never filled. Later missing segments beyond capture are unknown.",
                    "No device addresses, raw bytes, fingerprints, filenames, decryption or playback in output."
                ])


def read_capture(path):
    with Path(path).open("rb") as f:
        blob = f.read(MAX_CAPTURE+1)
    if len(blob) > MAX_CAPTURE:
        raise ValueError("Capture exceeds 64 MiB limit.")
    return blob


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcap", nargs="+", help="1–8 private classic Ethernet PCAPs")
    args = parser.parse_args()
    if not 1 <= len(args.pcap) <= MAX_INPUTS:
        parser.error("Supply 1–8 captures.")
    try:
        # Read captures sequentially rather than loading all files together.
        result = analyze(read_capture(p) for p in args.pcap)
    except (OSError, ValueError) as e:
        # Avoid disclosing local paths from OSError in a shared report.
        parser.error("Cannot read capture." if isinstance(e, OSError) else str(e))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
