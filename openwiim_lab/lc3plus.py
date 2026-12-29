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

    def context(self, role, duration_us=10000, frame_bytes=FRAME_BYTES):
        return Context(self.lib, role, duration_us, frame_bytes)

    def algorithmic_delay(self, duration_us):
        func=getattr(self.lib,"lc3_hr_delay_samples",None)
        if func is None:return None
        func.argtypes=[C.c_bool,C.c_int,C.c_int];func.restype=C.c_int
        samples=func(True,duration_us,RATE)
        return samples if samples>=0 else None


class Context:
    def __init__(self, lib, role, duration_us=10000, frame_bytes=FRAME_BYTES):
        if role not in ("encoder","decoder") or duration_us not in (2500,5000,10000) or type(frame_bytes) is not int or not 1<=frame_bytes<=400:
            raise ValueError("Invalid HR context parameters")
        self.lib, self.role = lib, role
        self.samples=RATE*duration_us//1_000_000;self.frame_bytes=frame_bytes
        size = getattr(lib, f"lc3_hr_{role}_size")(True, duration_us, RATE)
        if not size:
            raise RuntimeError(f"HR 48 kHz/{duration_us/1000:g} ms not supported")
        self.memory = C.create_string_buffer(size)
        self.handle = getattr(lib, f"lc3_hr_setup_{role}")(True, duration_us, RATE, 0, self.memory)
        if not self.handle:
            raise RuntimeError("Codec setup failed")

    def encode(self, samples):
        if self.role != "encoder" or len(samples) != self.samples:
            raise ValueError(f"Need {self.samples} mono S16 samples and encoder")
        pcm = (C.c_int16 * self.samples)(*samples)
        out = C.create_string_buffer(self.frame_bytes)
        rc = self.lib.lc3_encode(self.handle, 0, pcm, 1, self.frame_bytes, out)
        if rc:
            raise RuntimeError(f"Encode failed: {rc}")
        return out.raw

    def decode(self, block):
        if self.role != "decoder" or len(block) != self.frame_bytes:
            raise ValueError(f"Need one {self.frame_bytes}-byte block and decoder")
        pcm = (C.c_int16 * self.samples)()
        rc = self.lib.lc3_decode(self.handle, block, self.frame_bytes, 0, pcm, 1)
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


def benchmark(codec, seconds=2):
    """Eight independent mono HR contexts at equal 160 kbit/s/channel.
    
    CPU wall time includes Python/ctypes overhead; no audio device or network.
    """
    if type(seconds) is not int or not 1<=seconds<=10:
        raise ValueError("Benchmark duration must be 1–10 seconds")
    rows=[]
    for duration in (2500,5000,10000):
        n=RATE*duration//1_000_000
        size=duration*160_000//8_000_000
        row=dict(frame_ms=duration/1000,samples_per_frame=n,bytes_per_mono_frame=size,
                 channels=8,payload_mbit_s=1.28)
        try:
            enc=[codec.context("encoder",duration,size) for _ in range(8)]
            dec=[codec.context("decoder",duration,size) for _ in range(8)]
            # Seven distinct low-level diagnostic sine generators, one silent
            # channel. No wall time is spent generating signals in the codec loop.
            inputs=[[int(1200*math.sin(2*math.pi*(400+100*c)*j/RATE)) if c!=7 else 0
                     for j in range(RATE)] for c in range(8)]
            timings=[];peaks=[0]*8;errors=0
            for i in range(seconds*RATE//n):
                start_index=(i*n)%RATE
                blocks=[x[start_index:start_index+n] for x in inputs]
                start=time.perf_counter_ns()
                encoded=[e.encode(b) for e,b in zip(enc,blocks)]
                decoded=[d.decode(b) for d,b in zip(dec,encoded)]
                timings.append(time.perf_counter_ns()-start)
                for c,(rc,pcm) in enumerate(decoded):
                    errors+=rc!=0
                    if i>=10:peaks[c]=max(peaks[c],max(map(abs,pcm)))
            delay=codec.algorithmic_delay(duration)
            sorted_times=sorted(timings);average=sum(timings)/len(timings)/1e6
            row.update(status="measured",delay_samples=delay,
                       algorithmic_delay_ms=delay*1000/RATE if delay is not None else None,
                       avg_8ch_roundtrip_ms=average,
                       p95_8ch_roundtrip_ms=sorted_times[math.ceil(.95*len(timings))-1]/1e6,
                       max_8ch_roundtrip_ms=max(timings)/1e6,
                       average_frame_budget_percent=100*average/(duration/1000),
                       decode_errors=errors,decoded_peak_s16=peaks,
                       pass_=errors==0 and min(peaks[:7])>500 and peaks[7]<20)
            row["pass"]=row.pop("pass_")
        except RuntimeError as exc:
            row.update(status="unsupported_or_failed",error=str(exc),pass_=False)
            row["pass"]=row.pop("pass_")
        rows.append(row)
    return {"codec":"liblc3 HR candidate","sample_rate":RATE,"bitrate_per_channel":160000,
            "results":rows,"pass":all(r["pass"] for r in rows),
            "limitations":"Codec-library delay only; excludes frame acquisition, capture, network, jitter buffers, render and DAC. No WiiM negotiation or Rust-node transport verified."}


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
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--pcap", type=Path, help="Local classic Ethernet PCAP (64 MiB/100k packets max)")
    group.add_argument("--bench-low-latency",action="store_true",help="Offline 8-channel HR benchmark at 2.5/5/10 ms")
    parser.add_argument("--seconds",type=int,default=2,help="Benchmark audio duration per frame size (1–10 s)")
    args = parser.parse_args()
    try:
        codec = Codec()
        report = inspect(codec,args.pcap) if args.pcap else benchmark(codec,args.seconds) if args.bench_low_latency else self_test(codec)
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, indent=2))
    if not args.pcap and not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
