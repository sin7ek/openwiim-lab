"""Experimental fixed-format PCM ingress for the existing V7 Pulse monitor.

No device APIs, firmware, or grouping. TCP is a trusted-LAN raw PCM protocol,
not an audio-format negotiation protocol. The sender must decode/mute bitstreams.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
import select
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path

RATE = 48000
ROLES = ("FL", "FR", "C", "LFE", "SL", "SR", "HL", "HR")
PULSE_MAP = "front-left,front-right,front-center,lfe,side-left,side-right,aux0,aux1"
SINK = "openwiim_8ch"
BLOCK = 480  # 10ms
IEC_SYNC = b"\x72\xf8\x1f\x4e"


def parse_map(value):
    roles = tuple(value.split(","))
    if len(roles) not in (2, 6, 8):
        raise ValueError("input map must contain 2, 6 or 8 slots")
    active = [r for r in roles if r != "-"]
    if any(r not in ROLES for r in active) or len(set(active)) != len(active):
        raise ValueError("use unique logical roles or '-' (discard)")
    return roles


def private_ip(value):
    addr = ipaddress.IPv4Address(value)
    if not any(addr in ipaddress.IPv4Network(n) for n in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")):
        raise ValueError("numeric RFC1918 IPv4 or loopback required")
    return str(addr)


def remap(data, roles, gain_db=-18.0):
    """6/2/8 input channels to eight logical output channels; no upmix."""
    if len(data) % (2 * len(roles)):
        raise ValueError("incomplete PCM frame")
    if not math.isfinite(gain_db) or not -60 <= gain_db <= 0:
        raise ValueError("gain must be -60..0 dB")
    gain = 10 ** (gain_db / 20)
    mapping = [roles.index(role) if role in roles else None for role in ROLES]
    result = bytearray(len(data) // (2 * len(roles)) * 16)
    for i, frame in enumerate(struct.iter_unpack("<" + "h" * len(roles), data)):
        struct.pack_into("<8h", result, i * 16, *(
            round(frame[j] * gain) if j is not None else 0 for j in mapping))
    return bytes(result)


def interpolate(data, roles, phase, ratio):
    """Common-phase linear interpolation of all S16 channels, one output block."""
    fmt = "<" + "h"*len(roles)
    frames = list(struct.iter_unpack(fmt, data))
    out = bytearray(BLOCK*2*len(roles))
    for i in range(BLOCK):
        x = phase + i*ratio
        j = int(x)
        f = x-j
        struct.pack_into(fmt,out,i*2*len(roles),
                         *(round(a+(b-a)*f) for a,b in zip(frames[j],frames[j+1])))
    return bytes(out)


def sync_word(data):
    # Heuristic only: an aligned little-endian IEC61937 preamble is suspicious.
    # This can false-positive on PCM and cannot identify every bitstream.
    pos = data.find(IEC_SYNC)
    while pos >= 0:
        if pos % 2 == 0:
            return True
        pos = data.find(IEC_SYNC, pos + 1)
    return False


@dataclass
class Stats:
    connections: int = 0
    disconnects: int = 0
    connection_errors: int = 0
    input_frames: int = 0
    rendered_frames: int = 0
    consumed_frames: int = 0
    correction_ppm_peak: float = 0.0
    silent_frames: int = 0
    post_start_silent_frames: int = 0
    discarded_frames: int = 0
    underruns: int = 0
    overruns: int = 0
    prebuffer_starts: int = 0
    suspect_bitstream: int = 0
    incomplete_bytes: int = 0
    max_queue_frames: int = 0
    late_blocks: int = 0
    max_late_ms: float = 0.0


class Buffer:
    def __init__(self, roles, pre_ms=40, max_ms=200, correction="off"):
        if not 10 <= pre_ms <= max_ms <= 1000 or max_ms < pre_ms + 10:
            raise ValueError("10 <= prebuffer; max >= prebuffer + 10; max <= 1000 ms")
        if correction not in ("off", "adaptive"):
            raise ValueError("invalid clock correction")
        self.correction = correction
        self.phase = self.error_ema = self.ppm = 0.0
        self.roles, self.frame_bytes = roles, len(roles)*2
        self.target, self.capacity = RATE*pre_ms//1000, RATE*max_ms//1000
        self.data = bytearray()
        self.pending = b""
        self.last = b""
        self.ready = self.connected = self.fault = False
        self.started_audio = False
        self.stats = Stats()
        self.lock = threading.Lock()

    def _reset_clock(self):
        self.phase = self.error_ema = self.ppm = 0.0

    def _flush(self, expected=False):
        self.stats.discarded_frames += len(self.data)//self.frame_bytes
        if not expected:
            self.stats.incomplete_bytes += len(self.pending)
        self.data.clear()
        self.pending = self.last = b""
        self.ready = False
        self._reset_clock()

    def connect(self):
        with self.lock:
            self._flush()
            self.connected = True
            self.stats.connections += 1

    def disconnect(self, expected=False):
        with self.lock:
            self._flush(expected=expected)
            self.connected = False
            self.stats.disconnects += int(not expected)

    def feed(self, chunk):
        with self.lock:
            if self.fault or not self.connected:
                return
            raw = self.pending + chunk
            n = len(raw)//self.frame_bytes*self.frame_bytes
            frames, self.pending = raw[:n], raw[n:]
            self.stats.input_frames += n//self.frame_bytes
            if sync_word(self.last + frames):
                self.stats.suspect_bitstream += 1
                self.stats.discarded_frames += n//self.frame_bytes
                self.fault = True
                self._flush()
                return
            if frames:
                self.last = frames[-2:]
            self.data.extend(frames)
            if len(self.data) > self.capacity*self.frame_bytes:
                self.stats.overruns += 1
                # Discard stale audio, rather than grow latency unbounded.
                excess = len(self.data) - self.capacity*self.frame_bytes
                del self.data[:excess]
                self.stats.discarded_frames += excess//self.frame_bytes
                self.ready = False
                self._reset_clock()
            self.stats.max_queue_frames = max(self.stats.max_queue_frames,
                                               len(self.data)//self.frame_bytes)

    def take(self, gain_db):
        with self.lock:
            count = len(self.data)//self.frame_bytes
            if not self.ready and self.connected and not self.fault and count >= max(self.target, BLOCK+2 if self.correction == "adaptive" else BLOCK):
                self.ready = True
                self.stats.prebuffer_starts += 1
            ratio = 1.0
            needed = advance = BLOCK
            adaptive = self.ready and self.correction == "adaptive"
            if adaptive:
                # A slow queue servo, never an acoustic synchronizer. Output always
                # shares one fractional phase across all channels. The bounded
                # correction avoids chasing every TCP arrival or scheduler tick.
                self.error_ema = 0.98*self.error_ema + 0.02*(count-self.target)
                self.ppm = max(-500.0, min(500.0, 2.0*self.error_ema))
                self.stats.correction_ppm_peak = max(self.stats.correction_ppm_peak,
                                                     abs(self.ppm))
                ratio += self.ppm / 1e6
                advance = int(self.phase + BLOCK*ratio)
                needed = max(advance, int(self.phase+(BLOCK-1)*ratio)+2)
            if self.ready and count < needed:
                self.stats.underruns += 1
                # Preserve the partial incoming frame across a queue underrun.
                self.stats.discarded_frames += count
                self.data.clear()
                self.ready = False
                self._reset_clock()
            if not self.ready:
                self.stats.silent_frames += BLOCK
                if self.started_audio:
                    self.stats.post_start_silent_frames += BLOCK
                return bytes(BLOCK*16)
            raw = bytes(self.data[:needed*self.frame_bytes])
            del self.data[:advance*self.frame_bytes]
            self.started_audio = True
            self.stats.rendered_frames += BLOCK
            self.stats.consumed_frames += advance
            phase = self.phase
            if adaptive:
                self.phase = phase + BLOCK*ratio - advance
        if adaptive:
            raw = interpolate(raw, self.roles, phase, ratio)
        return remap(raw, self.roles, gain_db)

    def snapshot(self):
        with self.lock:
            return dict(asdict(self.stats), queue_frames=len(self.data)//self.frame_bytes,
                        connected=self.connected, prebuffered=self.ready, fault=self.fault,
                        correction_ppm=round(self.ppm, 3))


def tcp_reader(buf, host, port, stop):
    while not stop.is_set() and not buf.fault:
        connected = False
        try:
            with socket.create_connection((host, port), timeout=1.0) as sock:
                sock.settimeout(0.5)
                buf.connect()
                connected = True
                while not stop.is_set() and not buf.fault:
                    try:
                        chunk = sock.recv(16384)
                    except socket.timeout:
                        # Stalled input is treated as a lost session.
                        break
                    if not chunk:
                        break
                    buf.feed(chunk)
        except OSError:
            with buf.lock:
                buf.stats.connection_errors += 1
        finally:
            if connected:
                buf.disconnect(expected=stop.is_set())
        stop.wait(0.5)


def pulse_command():
    # The only supported live destination is the existing local null sink.
    state = json.loads(subprocess.check_output(
        ["pactl", "--format=json", "list", "sinks"], text=True, timeout=5))
    candidates = [s for s in state if s.get("name") == SINK]
    if len(candidates) != 1:
        raise RuntimeError("create the documented openwiim_8ch null sink first")
    s = candidates[0]
    channel_map = s.get("channel_map")
    if isinstance(channel_map, list):
        channel_map = ",".join(channel_map)
    # Pulse accepts various string sample specifications; require exact format.
    spec = s.get("sample_specification", "")
    if (s.get("driver") != "module-null-sink.c" or channel_map != PULSE_MAP
            or spec != "s16le 8ch 48000Hz"):
        raise RuntimeError(f"unexpected null sink format/driver: {spec!r}; {channel_map!r}")
    return ["pacat", "--playback", "--raw", "--device="+SINK,
            "--format=s16le", "--rate=48000", "--channels=8",
            "--channel-map="+PULSE_MAP, "--no-remix", "--no-remap",
            "--latency-msec=20", "--process-time-msec=10",
            "--client-name=OpenSurround-ingress"]


def write_bounded(fd, block, timeout=0.25):
    deadline = time.monotonic() + timeout
    rest = memoryview(block)
    while rest:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
            raise RuntimeError("Pulse sink stalled")
        try:
            n = os.write(fd, rest)
        except BlockingIOError:
            continue
        if n <= 0:
            raise RuntimeError("Pulse sink closed")
        rest = rest[n:]


def run(args):
    buf = Buffer(parse_map(args.input_map), args.prebuffer_ms, args.max_buffer_ms, args.clock_correction)
    host = private_ip(args.host)
    if not 1 <= args.port <= 65535 or not 1 <= args.seconds <= 21600:
        raise ValueError("invalid port or duration (1..21600 seconds)")
    if args.pulse and not args.confirm:
        raise ValueError("--pulse requires --confirm; set safe receiver volumes first")
    if not math.isfinite(args.gain_db) or not -60 <= args.gain_db <= 0:
        raise ValueError("gain must be -60..0 dB")
    command = pulse_command() if args.pulse else None
    proc = None
    thread = None
    stop = threading.Event()
    started = time.monotonic()
    report = {"input": "tcp-raw", "rate": RATE, "input_map": buf.roles,
              "output_map": ROLES, "gain_db": args.gain_db,
              "destination": SINK if args.pulse else "discard",
              "requested_seconds": args.seconds, "prebuffer_ms": args.prebuffer_ms,
              "max_buffer_ms": args.max_buffer_ms, "clock_correction": args.clock_correction,
              "limitations": "Raw format assumed, not negotiated. Local pacing and queue "
              "only; silence from upstream indistinguishable from audio silence. "
              "No acoustic, receiver or Pulse DAC verification."}
    report_file = Path(args.report).open("x", encoding="utf-8") if args.report else None
    error = None
    try:
        if command:
            proc = subprocess.Popen(command, stdin=subprocess.PIPE, bufsize=0)
            os.set_blocking(proc.stdin.fileno(), False)
        thread = threading.Thread(target=tcp_reader, args=(buf, host, args.port, stop), daemon=True)
        thread.start()
        start = time.monotonic()
        next_tick = start
        next_report = start + 5.0
        while time.monotonic() < start + args.seconds:
            now = time.monotonic()
            if now < next_tick:
                time.sleep(next_tick-now)
            now = time.monotonic()
            late = now - next_tick
            if late > 0.010:
                with buf.lock:
                    buf.stats.late_blocks += 1
                    buf.stats.max_late_ms = max(buf.stats.max_late_ms, late*1000)
                # No catch-up bursts after a scheduler stall.
                next_tick = now
            block = buf.take(args.gain_db)
            if proc:
                if proc.poll() is not None:
                    raise RuntimeError("pacat exited")
                write_bounded(proc.stdin.fileno(), block)
            if buf.fault:
                raise RuntimeError("suspected IEC61937 bitstream; muted, restart only after source check")
            next_tick += BLOCK/RATE
            if now >= next_report:
                print(json.dumps(buf.snapshot()), file=sys.stderr, flush=True)
                next_report = now + 5.0
    except KeyboardInterrupt:
        error = "interrupted"
    except (OSError, RuntimeError) as exc:
        error = str(exc)
    finally:
        stop.set()
        if thread:
            thread.join(2)
        if proc:
            # Stop the playback client rather than wait for a long drain.
            proc.terminate() if proc.poll() is None else None
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdin.close()
        report.update(buf.snapshot(), elapsed_s=round(time.monotonic()-started, 3),
                      error=error)
        report["digital_input_observed"] = report["rendered_frames"] > 0
        report["pass"] = (error is None and report["digital_input_observed"]
                          and report["underruns"] == report["overruns"] == 0
                          and report["disconnects"] == 0 and report["connections"] == 1
                          and report["post_start_silent_frames"] == 0
                          and report["rendered_frames"] >= RATE * max(0.5, args.seconds-1)
                          and report["late_blocks"] == 0 and report["incomplete_bytes"] == 0)
        if report_file:
            with report_file:
                json.dump(report, report_file, indent=2)
                report_file.write("\n")
        print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1


def fixture(port, seconds, channels):
    """Loopback-only diagnostic source; fixed low-amplitude independent samples."""
    if not 1 <= port <= 65535 or not 1 <= seconds <= 120:
        raise ValueError("fixture port/duration invalid")
    block = b"".join(struct.pack("<" + "h"*channels,
                      *(round(100*(j+1)*math.sin(2*math.pi*(j+1)*i/BLOCK))
                        for j in range(channels))) for i in range(BLOCK))
    with socket.socket() as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        srv.settimeout(15)
        print(f"Fixture listening on localhost:{port}", file=sys.stderr, flush=True)
        conn, _ = srv.accept()
        with conn:
            conn.settimeout(1)
            start = time.monotonic()
            for i in range(seconds*100):
                time.sleep(max(0, start+i*0.01-time.monotonic()))
                try:
                    conn.sendall(block)
                except (BrokenPipeError, ConnectionResetError):
                    break
    return 0


def convert_stream(source, destination, roles, gain_db):
    frame_bytes = 2 * len(roles)
    pending = last = b""
    while True:
        chunk = source.read(16384)
        if not chunk:
            break
        raw = pending + chunk
        n = len(raw)//frame_bytes*frame_bytes
        frames, pending = raw[:n], raw[n:]
        if sync_word(last + frames):
            raise ValueError("suspected IEC61937; refusing conversion")
        if frames:
            last = frames[-2:]
            destination.write(remap(frames, roles, gain_db))
    if pending:
        raise ValueError("incomplete PCM frame at EOF")
    destination.flush()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("tcp", help="receive fixed S16LE/48k PCM; discard by default")
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=4010)
    p.add_argument("--input-map", default="FL,FR,C,LFE,SL,SR")
    p.add_argument("--seconds", type=int, default=120)
    p.add_argument("--prebuffer-ms", type=int, default=40)
    p.add_argument("--max-buffer-ms", type=int, default=200)
    p.add_argument("--gain-db", type=float, default=-18)
    p.add_argument("--clock-correction", choices=("off","adaptive"), default="off")
    p.add_argument("--pulse", action="store_true")
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--report")
    c = sub.add_parser("convert", help="map trusted raw S16LE/48k PCM stdin to 8ch stdout (no pacing)")
    c.add_argument("--input-map", default="FL,FR,C,LFE,SL,SR")
    c.add_argument("--gain-db", type=float, default=-18)
    f = sub.add_parser("fixture", help="serve synthetic diagnostic PCM on localhost only")
    f.add_argument("--port", type=int, default=4010)
    f.add_argument("--seconds", type=int, default=30)
    f.add_argument("--channels", type=int, choices=(2,6,8), default=6)
    args = parser.parse_args()
    try:
        if args.action == "tcp":
            return run(args)
        if args.action == "convert":
            return convert_stream(sys.stdin.buffer, sys.stdout.buffer, parse_map(args.input_map), args.gain_db)
        return fixture(args.port, args.seconds, args.channels)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
