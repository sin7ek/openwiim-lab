"""Offline-only LC3plus HR experiment; never sends or exports captured audio."""
import argparse
import ctypes as C
import json
import math
import struct
import time
from pathlib import Path
from .transport import packets, udp, MAGIC, MAX_STREAMS

RATE, SAMPLES, FRAME_BYTES = 48000, 480, 200
MAX_LOCAL_CAPTURE = 64 * 1024 * 1024


class Codec:
    def __init__(self):
        try:
            self.lib = C.CDLL("liblc3.so.1")
            for role in ("encoder", "decoder"):
                size = getattr(self.lib, f"lc3_hr_{role}_size")
                size.argtypes = [C.c_bool, C.c_int, C.c_int]
                size.restype = C.c_uint
                setup = getattr(self.lib, f"lc3_hr_setup_{role}")
                setup.argtypes = [C.c_bool, C.c_int, C.c_int, C.c_int, C.c_void_p]
                setup.restype = C.c_void_p
            self.lib.lc3_encode.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_int, C.c_int, C.c_void_p]
            self.lib.lc3_decode.argtypes = [C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_void_p, C.c_int]
            self.lib.lc3_encode.restype = self.lib.lc3_decode.restype = C.c_int
        except (OSError, AttributeError) as exc:
            raise RuntimeError("Need liblc3.so.1 with HR API (Debian: apt install liblc3-1)") from exc

    def context(self, role):
        return Context(self.lib, role)


class Context:
    def __init__(self, lib, role):
        self.lib, self.role = lib, role
        size = getattr(lib, f"lc3_hr_{role}_size")(True, 10000, RATE)
        if not size:
            raise RuntimeError("HR 48 kHz/10 ms not supported")
        self.memory = C.create_string_buffer(size)
        self.handle = getattr(lib, f"lc3_hr_setup_{role}")(True, 10000, RATE, 0, self.memory)
        if not self.handle:
            raise RuntimeError("Codec setup failed")

    def encode(self, samples):
        if self.role != "encoder" or len(samples) != SAMPLES:
            raise ValueError("Need 480 mono S16 samples and encoder")
        pcm = (C.c_int16 * SAMPLES)(*samples)
        out = C.create_string_buffer(FRAME_BYTES)
        rc = self.lib.lc3_encode(self.handle, 0, pcm, 1, FRAME_BYTES, out)
        if rc:
            raise RuntimeError(f"Encode failed: {rc}")
        return out.raw

    def decode(self, block):
        if self.role != "decoder" or len(block) != FRAME_BYTES:
            raise ValueError("Need one 200-byte block and decoder")
        pcm = (C.c_int16 * SAMPLES)()
        rc = self.lib.lc3_decode(self.handle, block, FRAME_BYTES, 0, pcm, 1)
        return rc, pcm


def self_test(codec):
    enc = [codec.context("encoder") for _ in range(2)]
    dec = [codec.context("decoder") for _ in range(2)]
    results = []
    start = time.perf_counter()
    for active in (0, 1):
        peak = [0, 0]
        errors = 0
        for frame in range(30):
            tone = [int(1000 * math.sin(2*math.pi* (440 if active == 0 else 660) *
                      (frame*SAMPLES+i)/RATE)) for i in range(SAMPLES)]
            blocks = [enc[c].encode(tone if c == active else [0]*SAMPLES) for c in range(2)]
            for c, block in enumerate(blocks):
                rc, pcm = dec[c].decode(block)
                errors += rc != 0
                # Ignore initial codec transition frames.
                if frame >= 10:
                    peak[c] = max(peak[c], max(map(abs, pcm)))
        results.append({"active_half": active, "decoded_peak_s16": peak, "decode_errors": errors,
                        "pass": not errors and peak[active] > 500 and peak[1-active] < 20})
    return {"codec": "LC3plus HR candidate", "sample_rate": RATE, "frame_ms": 10,
            "bytes_per_mono_frame": FRAME_BYTES, "tests": results,
            "elapsed_s": round(time.perf_counter()-start, 4),
            "pass": all(r["pass"] for r in results),
            "limitations": "Synthetic offline roundtrip; no actual receiver acceptance or channel mapping."}


def inspect(codec, path):
    with Path(path).open("rb") as f:
        blob = f.read(MAX_LOCAL_CAPTURE+1)
    streams = {}
    for _, frame in packets(blob, max_capture=MAX_LOCAL_CAPTURE):
        item = udp(frame)
        if not item:
            continue
        key, data = item
        if len(data) != 456 or data[:4] != MAGIC or data[4:8] != b"\xc8\x01\x05\x00":
            continue
        if key not in streams:
            if len(streams) >= MAX_STREAMS:
                raise ValueError("Too many streams; filter PCAP first")
            streams[key] = {"dec": None, "seen": set(), "last": None,
                            "frames": 0, "accepted_blocks": 0, "other_status_blocks": 0,
                            "equal_halves": 0, "active_halves": [0, 0],
                            "decoder_resets": 0}
        s = streams[key]
        seq, tick = struct.unpack_from("<IQ", data, 12)
        if (seq, tick) in s["seen"]:
            continue
        s["seen"].add((seq, tick))
        if s["last"] is None or (seq-s["last"]) % 2**32 != 1:
            s["dec"] = [codec.context("decoder") for _ in range(2)]
            s["decoder_resets"] += 1
        s["last"] = seq
        blocks = [data[56:256], data[256:456]]
        s["frames"] += 1
        s["equal_halves"] += blocks[0] == blocks[1]
        for c, block in enumerate(blocks):
            rc, pcm = s["dec"][c].decode(block)
            s["accepted_blocks"] += rc == 0
            s["other_status_blocks"] += rc != 0
            if rc == 0:
                s["active_halves"][c] += max(map(abs, pcm)) > 20
    return {"streams": [{"stream": f"stream_{i}", **{k:v for k,v in s.items()
                         if k not in ("dec", "seen", "last")}}
                        for i,s in enumerate(streams.values(), 1)],
            "limitations": "Aggregate diagnostic only. Decode acceptance does not prove codec negotiation, actual audio routing or fidelity. Activity threshold 20 S16; state resets on sequence gaps."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pcap", type=Path, help="Local classic Ethernet PCAP (64 MiB/100k packets max)")
    args = parser.parse_args()
    try:
        codec = Codec()
        report = inspect(codec, args.pcap) if args.pcap else self_test(codec)
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, indent=2))
    if not args.pcap and not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
