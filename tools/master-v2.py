#!/usr/bin/env python3
"""OpenSurround Master V2.0: bounded, isolated, owned-device stereo experiment.

The proven A31 backend is not modified on disk. A temporary exact-hash
overlay preserves the established native MP3 encoder experiment. The
multi-channel router is real but offline; live transport is one receiver.
"""
import argparse
import array
import base64
import fcntl
import http.client
import importlib.util
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SOURCE = REPO / "research/native-pcm-milestone"
V2_SOURCE = REPO / "research/master-v2"
RATES = (44100, 48000)
PCM_HEADER_RATES = (44100, 48000)
PCM_HEADER_MAX_SECONDS = 120
PCM_HEADER_VOLUME_CAP_OPTIONAL = True
# Own synthetic identity, already embedded in cb6 node+36. No device ID substitution.
MASTER_UUID = "A05300000000000000000001"
QUEUE_CAPACITIES = (1024, 2048, 4096, 8192)
MAX_SECONDS = 120
ROUTES = {
    "front": ("FL", "FR", 0, 1, 440, 660),
    "center-sub": ("C", "LFE", 2, 3, 550, 80),
    "surround": ("SL", "SR", 4, 5, 770, 990),
    "height": ("HL", "HR", 6, 7, 880, 1100),
}
PRIVATE = tuple(ipaddress.ip_network(n) for n in
                ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
HDR_FINAL = re.compile(r"MV2_HEADER_FINAL pcm=(\d+) meta=(\d+) pending=(\d+)$")
MV2_LINE = re.compile(
    r"MV2_INPUT (sample|final) writes=(\d+) frames=(\d+) "
    r"first_frames=(\d+) elapsed_ns=(-?\d+) clock_errors=(\d+)$")


def baseline():
    spec = importlib.util.spec_from_file_location("a31_baseline", HERE / "a31-mp3-test.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rates_and_seconds(rate, seconds):
    if rate not in RATES or not 1 <= seconds <= MAX_SECONDS:
        raise ValueError(f"Expected 44.1/48 kHz and 1..{MAX_SECONDS} seconds")


def plan():
    return {
        "version": "2.0.0-experimental",
        "channel_order": ["FL", "FR", "C", "LFE", "SL", "SR", "HL", "HR"],
        "pairs": [{"id": name, "left": v[0], "right": v[1],
                   "channel_indices": [v[2], v[3]], "diagnostic_hz": [v[4], v[5]]}
                  for name, v in ROUTES.items()],
        "live_backend": "A31 WMRM 4.2 / QEMU MIPS / MP3 or experimental PCM",
        "live_receiver_limit": 1,
        "offline_router": "8-channel interleaved little-endian signed 16-bit PCM",
        "shared_clock_multi_receiver": "not yet implemented or validated"
    }


def route_pcm(source, dest, rate):
    """Split raw eight-channel frames; no downmix, resampling, gain or transport."""
    size = source.stat().st_size
    if not size or size % 16 or size > rate * 16 * MAX_SECONDS:
        raise ValueError("Input must contain whole 8-channel S16LE frames, at most 120 s")
    if rate not in RATES:
        raise ValueError("Unsupported sample rate")
    dest.mkdir(parents=False, exist_ok=False)
    # Write into a new directory only. On failure retain explicit partial files.
    from contextlib import ExitStack
    with ExitStack() as stack:
        src = stack.enter_context(source.open("rb"))
        outs = {name: stack.enter_context((dest / (name + ".pcm")).open("xb"))
                for name in ROUTES}
        remaining = size
        while remaining:
            block = src.read(min(65536, remaining))
            if not block or len(block) % 16:
                raise ValueError("Input file truncated/changed while routing")
            remaining -= len(block)
            for name, route in ROUTES.items():
                lo = route[2] * 2
                outs[name].write(b"".join(block[i+lo:i+lo+4]
                                          for i in range(0, len(block), 16)))
        if src.read(1):
            raise ValueError("Input grew during routing")
    result = {"sample_rate": rate, "frames": size // 16, "channels_per_pair": 2,
              "bytes_per_pair": size // 4, "format": "S16_LE", "layout": plan()["pairs"]}
    (dest / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def make_tone(path, rate, seconds, dbfs, pair):
    rates_and_seconds(rate, seconds)
    if dbfs not in (-26, -18, -12):
        raise ValueError("Unsupported diagnostic peak")
    peak = round(32767 * 10 ** (dbfs / 20))
    left, right = ROUTES[pair][4:]
    total = rate * seconds
    # Chunked generation; no music, no external recording and no retained media.
    with path.open("wb") as file:
        for start in range(0, total, 8192):
            out = array.array("h")
            for i in range(start, min(start + 8192, total)):
                t = i / rate
                gain = peak * min(1.0, t * 10, (total - i - 1) * 10 / rate)
                out.extend((round(gain * math.sin(2*math.pi*left*t)),
                            round(gain * math.sin(2*math.pi*right*t))))
            if sys.byteorder != "little":
                out.byteswap()
            file.write(out.tobytes())


def generated_assembly(base, rate, bitrate, volume, pacing, codec="mp3", pcm_header="native"):
    asm = base.assembly((SOURCE / "wmrm-pcm-clocked.S").read_text(),
                        bitrate, volume, rate, pacing, codec)
    if asm.count(f'    .org node+36\n    .asciz "{MASTER_UUID}"') != 1:
        raise ValueError("Synthetic master UUID differs from identity fixture")
    # The accepted count is still in v0 after the pointer/count updates.
    # Preserve it through the instrumentation call so pacing remains unchanged.
    mark = "    subu $s3,$s3,$v0\n    li $s5,100\n"
    asm = base.replace_once(asm, mark, mark + """
    sw $v0,20($sp)
    move $a0,$v0
    lw $25,%call16(mv2_note)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    lw $v0,20($sp)
""")
    asm = base.replace_once(asm, "playback_done:\n", """playback_done:
    lw $25,%call16(mv2_report)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
""")
    if pcm_header == "divide10":
        if codec != "pcm" or rate not in PCM_HEADER_RATES:
            raise ValueError("Header experiment requires PCM input at 44100 or 48000 Hz")
        # Initiate the interposer before WMRM and report only after native deinit.
        asm = base.replace_once(asm, "    la $a0,callbacks", """    lw $25,%call16(mv2_header_init)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    la $a0,callbacks""")
        asm = base.replace_once(asm, "    li $a0,0\n    b finish", """    lw $gp,16($sp)
    lw $25,%call16(mv2_header_report)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    li $a0,0
    b finish""")
    elif pcm_header != "native":
        raise ValueError("Unknown PCM header mode")
    return asm


def generated_renderer(base, rate, renderer, pacing, sink="fifo", queue_probe=False,
                       queue_frames=2048):
    if queue_frames not in QUEUE_CAPACITIES:
        raise ValueError("Unsupported virtual queue capacity")
    if queue_frames != 2048 and renderer != "precise":
        raise ValueError("Non-default virtual queues require precise renderer")
    source = base.replace_once((SOURCE / "wmrm-virtual-clock-bridge.c").read_text(),
                               "#define RATE 44100U", f"#define RATE {rate}U")
    source = base.replace_once(source, "#define CAPACITY 2048U",
                               f"#define CAPACITY {queue_frames}U")
    if renderer == "precise":
        start = source.index("static int drain(void)\n{")
        end = source.index("\nint v_init(", start)
        source = source[:start] + """
#include "clock_core.h"
static int drain(void)
{
    struct timespec now;
    if (clock_gettime(1, &now) != 0)
        return -1;
    long long ns = ((long long)now.tv_sec - last.tv_sec) * 1000000000LL
                   + now.tv_nsec - last.tv_nsec;
    if (ns < 0)
        return -1;
    int result = mv2_consume(&queued, &fraction, RATE, (unsigned long long)ns);
    if (result == 0)
        last = now;
    return result;
}
""" + source[end:]
    if sink == "discard":
        # Identical virtual clock/queue, but no cross-process local PCM copy.
        begin = source.index("    if (init_count >= 2 && data && frames <= 8192) {")
        end = source.index("\n    return frames;", begin)
        source = source[:begin] + "    /* V2 discard sink: no FIFO copy. */\n" + source[end:]
    elif sink != "fifo":
        raise ValueError("Unsupported sink")
    if queue_probe:
        if renderer != "precise":
            raise ValueError("Queue probe requires precise renderer")
        source = base.replace_once(source, "static unsigned queued;",
            """static unsigned queued;
static unsigned mv2_probe_started, mv2_empty_events;
static unsigned long long mv2_unserved_frames, mv2_max_poll_ns;""")
        source = base.replace_once(source, "    int result = mv2_consume", """
    if (mv2_probe_started && ns > 0 && ns <= 3600000000000LL) {
        unsigned long long elapsed = (unsigned long long)ns;
        unsigned long long demand = (elapsed * RATE + fraction) / 1000000000ULL;
        if (demand > queued) {
            mv2_empty_events++;
            mv2_unserved_frames += demand - queued;
        }
        if (elapsed > mv2_max_poll_ns)
            mv2_max_poll_ns = elapsed;
    }
    int result = mv2_consume""")
        source = base.replace_once(source, "    writes = 0;",
            """    writes = 0;
    mv2_probe_started = mv2_empty_events = 0;
    mv2_unserved_frames = mv2_max_poll_ns = 0;""")
        source = base.replace_once(source, "        queued += n;",
            """        queued += n;
        if (n) mv2_probe_started = 1;""")
        source = base.replace_once(source, "    unsigned delay = queued;",
            """    unsigned delay = queued;
    unsigned empty = mv2_empty_events;
    unsigned long long unserved = mv2_unserved_frames;
    unsigned long long max_poll = mv2_max_poll_ns;""")
        source = base.replace_once(source, 'char msg[128];','char msg[256];')
        source = base.replace_once(source,
            '"VPCM write=%u frames=%u queued=%u\\n",\n            index, frames, delay);',
            '"VPCM write=%u frames=%u queued=%u empty_events=%u unserved_frames=%llu max_poll_ns=%llu\\n",\n            index, frames, delay, empty, unserved, max_poll);')
    if pacing == "absolute":
        source += base.ABSOLUTE_PACER
    return source + "\n" + (V2_SOURCE / "telemetry.c").read_text()


def parse_input(line, rate):
    # Native logging is concurrent; a prefix may precede our intact record.
    m = MV2_LINE.search(line.strip())
    if not m:
        return None
    kind, writes, frames, first, elapsed, errors = m.groups()
    writes, frames, first, elapsed, errors = map(int, (writes, frames, first, elapsed, errors))
    if not writes or not 0 < first <= frames or elapsed < 0:
        return None
    expected_ns = (frames - first) * 1_000_000_000 // rate
    point = {"kind": kind, "writes": writes, "frames": frames,
             "first_frames": first, "elapsed_ns": elapsed,
             "expected_ns": expected_ns, "input_residual_ms": (elapsed-expected_ns)/1e6,
             "clock_errors": errors}
    if kind == "final":
        # Final is recorded AFTER the final write's pacing sleep. Compare
        # against the full input duration, not frames minus the first block.
        point["completion_residual_ms"] = (elapsed - frames*1_000_000_000//rate)/1e6
    return point


def is_local_private(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in net for net in PRIVATE):
        raise ValueError("Only RFC1918 IPv4 addresses are accepted")
    return str(ip)


def legacy_api(ip, command):
    # Explicit opt-in local HTTP. No redirects, retries or external endpoints.
    ip = is_local_private(ip)
    conn = http.client.HTTPConnection(ip, 80, timeout=5)
    try:
        conn.request("GET", "/httpapi.asp?command=" + command)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local legacy API returned HTTP {response.status}")
        body = response.read(65537)
        if len(body) > 65536:
            raise RuntimeError("Local API response too large")
        return body.decode()
    finally:
        conn.close()


def join_command(master, mode):
    master = is_local_private(master)
    if mode == "legacy":
        return f"ConnectMasterAp:JoinGroupMaster:eth{master}:wifi0.0.0.0"
    if mode == "modern":
        return f"multiroom:JoinGroup:IP={master}:uuid={MASTER_UUID}"
    raise ValueError("Unsupported join mode")


def join_result(response):
    """Record bounded local API evidence; do not broaden the accepted ACK."""
    return {"join_ack_ok": response.strip().lower() == "ok",
            "join_response": response[:512],
            "join_response_truncated": len(response) > 512,
            "join_response_chars": len(response)}


def preflight(base, ip, name, player_command="getPlayerStatusEx", allow_playing=True):
    """Explicit confirmed playback may replace audio on a standalone device.
    Keep the old idle policy available for reproducible reference runs."""
    status = json.loads(base.api(ip, "getStatusEx"))
    player = json.loads(base.api(ip, player_command))
    names = {name, base64.b64encode(name.encode()).decode()}
    if not name or status.get("DeviceName") not in names:
        raise RuntimeError("Unexpected DeviceName; verify receiver IP and name")
    group = str(status.get("group"))
    state = player.get("status")
    idle_none = state == "none" and all(
        str(player.get(k)) == "0" for k in ("curpos", "totlen")
    )
    if group != "0" or (not allow_playing and not (state == "stop" or idle_none)):
        raise RuntimeError(f"Receiver must be standalone (group={group}, status={state})")
    # group=0 may also describe an active leader; do not take over a known group.
    try:
        topology=json.loads(base.api(ip,"multiroom:getSlaveList"))
    except (OSError,ValueError,RuntimeError):
        topology={}
    if isinstance(topology,dict) and (str(topology.get("slaves","0")) not in ("0","None") or topology.get("slave_list")):
        raise RuntimeError(f"{ip} / {name} has active followers; ungroup first")
    volume = int(player["vol"])
    if not 0 <= volume <= 100 or str(player.get("mute")) != "0":
        raise RuntimeError("Receiver muted or invalid volume; set volume manually and unmute")
    print(f"Preflight PASS: {ip} / {name} standalone, status={state}, volume={volume}%", flush=True)
    return volume


def library_for_codec(base, elf, codec):
    if codec == "mp3":
        return base.patch(elf)
    if codec == "pcm":
        if base.sha(elf) != base.EXPECTED:
            raise ValueError("Unexpected A31 ELF; PCM requires verified original library")
        return elf  # exact original bytes; no encoder-reset or other patch
    raise ValueError("Unsupported codec")


def build(base, args, work, root, volume, router=False):
    tools = {name: shutil.which(name) for name in
             ("mipsel-linux-gnu-gcc", "qemu-mipsel", "bwrap", "timeout", "cat")}
    missing = [k for k, v in tools.items() if not v]
    if missing:
        raise RuntimeError("Missing NUC tools: " + ", ".join(missing))
    elf = (root / "system/workdir/lib/libwmrm.so").read_bytes()
    overlay = work / "overlay"
    overlay.mkdir()
    (overlay / "libwmrm.so").write_bytes(library_for_codec(base, elf, args.codec))
    asm = work / "test.S"
    asm.write_text(generated_assembly(base, args.sample_rate, args.bitrate, volume, args.pacing, args.codec, args.pcm_header))
    if router:
        asm.write_text(base.replace_once(asm.read_text(), "slave_ready:\n", """slave_ready:
    lw $25,%call16(mv3_wait_ready)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
"""))
    # V5 only: one bounded carrier fixture, continuously advancing native time.
    period = getattr(args, "periodic_bytes", None)
    if period is not None:
        total = args.seconds * args.sample_rate * 4
        if not router or period <= 0 or period % 4096 or total % period:
            raise ValueError("Invalid periodic carrier")
        code = asm.read_text()
        code = base.replace_once(code, "    la $s3,pcm_end\n    subu $s3,$s3,$s2",
                                 f"    li $s3,{total}")
        # Limit the write to the remaining bytes before the wrap, even after
        # a partial native write. Keep v0 and the cumulative remaining count.
        code = base.replace_once(code, "    movn $s4,$s3,$t0\n",
            """    movn $s4,$s3,$t0
    la $t1,pcm_end
    subu $t1,$t1,$s2
    sltu $t0,$t1,$s4
    movn $s4,$t1,$t0
""")
        code = base.replace_once(code, "    addu $s2,$s2,$v0\n",
            """    addu $s2,$s2,$v0
    la $t1,pcm_end
    bne $s2,$t1,mv5_no_wrap
    nop
    la $s2,pcm_data
mv5_no_wrap:
""")
        asm.write_text(code)
    renderer = work / "renderer.c"
    renderer.write_text(generated_renderer(base, args.sample_rate, args.renderer, args.pacing, args.sink, args.queue_probe, args.queue_frames))
    if not router:
        make_tone(work / "test.pcm", args.sample_rate, args.seconds, args.tone_dbfs, args.pair)
    guestlib = root / "system/workdir/lib"
    syslib = root / "lib"
    exe = work / "probe"
    header_args = []
    if router:
        header_args = ["-Wl,-E","-fno-builtin",f"-DMV2_PCM_RATE={args.sample_rate}",
                       "-I",str(work),str(V2_SOURCE / "pcm_router_shim.c")]
    elif args.pcm_header == "divide10":
        header_args = ["-Wl,-E", "-fno-builtin", f"-DMV2_PCM_RATE={args.sample_rate}",
                       f"-DLAB_RECEIVER_IP_LE={int.from_bytes(ipaddress.IPv4Address(args.receiver).packed,'little')}",
                       str(V2_SOURCE / "pcm_header_shim.c")]
    subprocess.run([tools["mipsel-linux-gnu-gcc"], "-mips32r2", "-mabi=32",
        "-mhard-float", "-O2", "-fPIC", "-fno-stack-protector", "-nostdlib",
        "-no-pie", "-Wl,-e,_start", "-Wl,--hash-style=sysv",
        "-Wl,--dynamic-linker=/lib/ld-uClibc.so.0",
        "-Wl,--allow-shlib-undefined", f"-Wl,-rpath-link,{guestlib}",
        f"-Wl,-rpath-link,{syslib}", "-Wl,--no-as-needed",
        f"-L{guestlib}", f"-L{syslib}", f'-DLAB_MASTER_IP="{args.master}"',
        f"-DLAB_MASTER_IP_LE={int.from_bytes(ipaddress.IPv4Address(args.master).packed,'little')}",
        "-I", str(V2_SOURCE), str(asm), str(renderer), *header_args,
        "-l:libwmrm.so", "-l:libcrypto.so.1.1", "-l:libpthread.so.0",
        "-l:librt.so.0", "-l:libdl.so.0", "-l:libc.so.0", "-lgcc",
        "-o", str(exe)], cwd=work, check=True, timeout=120)
    return tools, exe


def stop_process(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        # timeout and bwrap share their own process session; terminate
        # only this experiment. Never kill a pre-existing NUC service.
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=5)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)


def run(args, work, result):
    base = baseline()
    args.master = is_local_private(args.master)
    args.receiver = is_local_private(args.receiver)
    if args.master == args.receiver:
        raise ValueError("Master and receiver must have distinct IPs")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as local:
        local.bind((args.master, 0))  # verify master IP belongs to this NUC
    root = args.root.expanduser().resolve()
    player_command = "getPlayerStatusEx"
    if args.api_scheme == "http":
        base.api = legacy_api
        player_command = "getPlayerStatus"
    volume = preflight(base, args.receiver, args.receiver_name, player_command)
    if volume > args.max_volume:
        result["preflight_failure"] = {"code":"volume_limit","volume":volume,"limit":args.max_volume}
        raise RuntimeError(f"Receiver volume {volume}% exceeds test limit {args.max_volume}%; lower it manually before retrying. No join attempted.")
    tools, exe = build(base, args, work, root, volume)
    print(f"BUILD PASS; codec={args.codec}, firmware read-only, temporary " +
          ("MP3 overlay." if args.codec == "mp3" else "byte-identical PCM library copy."), flush=True)
    bridge = work / "bridge"
    bridge.mkdir()
    fifo = bridge / "audio.fifo"
    reader = None
    if args.sink == "fifo":
        os.mkfifo(fifo)
        reader = subprocess.Popen([tools["cat"], str(fifo)], stdout=subprocess.DEVNULL,
                                  start_new_session=True)
    proc = None
    thread = None
    joined = False
    ready = threading.Event()
    observed = set()
    points = []
    queue_points = []
    stamp_glitches = 0
    header_final = None
    lock = threading.Lock()
    try:
        cmd = [tools["timeout"], "--foreground", f"{args.seconds+55}s",
               tools["bwrap"], "--unshare-all", "--share-net", "--die-with-parent",
               "--new-session", "--ro-bind", str(root), "/guest",
               "--ro-bind", str(Path(tools["qemu-mipsel"]).resolve()), "/qemu-mipsel",
               "--ro-bind", str(exe), "/probe", "--ro-bind", str(work / "overlay"), "/overlay",
               "--bind", str(bridge), "/pcm-bridge", "--proc", "/proc", "--dev", "/dev",
               "--tmpfs", "/tmp", "--dir", "/var/run", "--", "/qemu-mipsel", "-L", "/guest",
               "-E", "LD_LIBRARY_PATH=/overlay:/guest/system/workdir/lib:/guest/lib", "/probe"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", bufsize=1, start_new_session=True)

        def relay():
            nonlocal stamp_glitches, header_final
            for line in proc.stdout:
                print(line, end="", flush=True)
                with lock:
                    for m in ("WMRM INIT OK", "ENCODER MODE 1", "ENCODER MODE NOT ONE",
                              "ENCODER MODE 0", "ENCODER MODE NOT ZERO",
                              "PCM WRITE OK", "CB8 SLAVE ADDED OK!", "SOUND INIT OK",
                              "MV2_HEADER_INIT OK", "MV2_HEADER_FAIL"):
                        if m in line:
                            observed.add(m)
                    if "WMRM INIT OK" in line:
                        ready.set()
                    if "Stamp Glitch Detect" in line:
                        stamp_glitches += 1
                    q = re.search(r"VPCM write=(\d+) frames=(\d+) queued=(\d+) empty_events=(\d+) unserved_frames=(\d+) max_poll_ns=(\d+)", line)
                    if q and len(queue_points) < 1000:
                        queue_points.append(dict(zip(("write","frames","queued","empty_events","unserved_frames","max_poll_ns"), map(int,q.groups()))))
                    hdr = HDR_FINAL.search(line.strip())
                    if hdr:
                        header_final = dict(zip(("pcm_records","metadata_records","pending_bytes"), map(int,hdr.groups())))
                    pt = parse_input(line, args.sample_rate)
                    if pt is not None and len(points) < 1000:
                        points.append(pt)

        thread = threading.Thread(target=relay, daemon=True)
        thread.start()
        if not ready.wait(8):
            raise RuntimeError("No master init, join not attempted")
        if args.pcm_header == "divide10" and "MV2_HEADER_INIT OK" not in observed:
            raise RuntimeError("Header shim not initialized; no join attempted")
        time.sleep(2)
        if preflight(base, args.receiver, args.receiver_name, player_command) != volume:
            raise RuntimeError("Receiver volume changed during build; rerun")
        if proc.poll() is not None:
            raise RuntimeError("Master stopped before join")
        joined = True  # even if response times out, a join may have occurred
        result["join_attempted"] = True
        print("JOIN API mode:", args.join_mode, flush=True)
        response = base.api(args.receiver, join_command(args.master, args.join_mode))
        result.update(join_result(response))
        print("JOIN acknowledged:", result["join_ack_ok"], flush=True)
        # JSON encoding keeps newline/control characters from masquerading as log events.
        print("JOIN response (local, max 512 chars):", json.dumps(result["join_response"], ensure_ascii=True),
              "[truncated]" if result["join_response_truncated"] else "", flush=True)
        if not result["join_ack_ok"]:
            raise RuntimeError("Device did not acknowledge join with OK; check group manually")
        rc = proc.wait(timeout=args.seconds + 50)
        thread.join(timeout=3)
        result["exit_code"] = rc
        with lock:
            final = next((p for p in reversed(points) if p["kind"] == "final"), None)
            expected_mode = "ENCODER MODE 1" if args.codec == "mp3" else "ENCODER MODE 0"
            wrong_mode = {"ENCODER MODE NOT ONE", "ENCODER MODE NOT ZERO",
                          "ENCODER MODE 0" if args.codec == "mp3" else "ENCODER MODE 1"}
            valid = (rc == 0 and not thread.is_alive() and
                     {"PCM WRITE OK", expected_mode, "CB8 SLAVE ADDED OK!"} <= observed and
                     not (wrong_mode & observed) and final is not None and
                     final["frames"] == args.sample_rate * args.seconds and final["clock_errors"] == 0)
            if args.pcm_header == "divide10":
                valid = (valid and "MV2_HEADER_FAIL" not in observed and header_final is not None
                         and header_final["pcm_records"] > 0 and header_final["pending_bytes"] == 0)
        result["sender_pass"] = bool(valid)
        if not valid:
            raise RuntimeError("Sender lifecycle, encoder mode or accepted sample count failed")
        print("SENDER PASS — listening/receiver timing still require verification.", flush=True)
    finally:
        stop_process(proc)
        stop_process(reader)
        if proc is not None:
            result.setdefault("exit_code", proc.poll())
        if thread:
            thread.join(timeout=3)
        with lock:
            result["markers"] = sorted(observed)
            result["sender_local_stamp_glitches"] = stamp_glitches
            result["input_timing"] = list(points)
            result["virtual_queue_samples"] = list(queue_points)
            if args.pcm_header == "divide10":
                result["pcm_header_result"] = header_final
        if joined:
            print("Check receiver group in WiiM Home; ungroup manually if needed.", flush=True)


def report_write(path, result):
    if path:
        # Never overwrite previously acquired evidence.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(result, file, indent=2)
            file.write("\n")


def compare_reports(paths):
    rows = []
    for path in paths:
        if path.stat().st_size > 2_000_000:
            raise ValueError("Report exceeds 2 MB")
        data = json.loads(path.read_text())
        if data.get("version") != "2.0.0-experimental":
            raise ValueError("Unexpected report schema")
        pts = data.get("input_timing", [])
        final = next((p for p in reversed(pts) if p.get("kind") == "final"), {})
        vals = [p["input_residual_ms"] for p in pts if isinstance(p.get("input_residual_ms"), (float,int))]
        accepted = [p["input_residual_ms"] for p in pts if p.get("kind") == "sample"
                    and isinstance(p.get("input_residual_ms"), (float,int))]
        rate = data["settings"].get("sample_rate")
        completion = None
        if rate in RATES and isinstance(final.get("frames"),int) and isinstance(final.get("elapsed_ns"),int):
            # Also correct the metric on existing V2 JSON reports.
            completion = (final["elapsed_ns"] - final["frames"]*1_000_000_000//rate)/1e6
        queue = (data.get("virtual_queue_samples") or [None])[-1]
        unserved_ms = queue["unserved_frames"] * 1000 / rate if queue and rate in RATES else None
        poll_ms = queue["max_poll_ns"] / 1e6 if queue else None
        rows.append({"file": path.name, "settings": data["settings"],
                     "sender_pass": data.get("sender_pass", False),
                     "accepted_frames": final.get("frames"),
                     "final_input_residual_ms": final.get("input_residual_ms"),
                     "max_abs_input_residual_ms": max(map(abs,vals)) if vals else None,
                     "max_abs_accepted_sample_residual_ms": max(map(abs,accepted)) if accepted else None,
                     "accepted_sample_residual_span_ms": max(accepted)-min(accepted) if accepted else None,
                     "completion_residual_ms": completion,
                     "sender_local_stamp_glitches": data.get("sender_local_stamp_glitches"),
                     "last_virtual_queue_sample": queue,
                     "virtual_queue_capacity_frames": data["settings"].get("queue_frames", 2048),
                     "codec": data["settings"].get("codec", "mp3"),
                     "pcm_header": data["settings"].get("pcm_header", "native"),
                     "pcm_header_result": data.get("pcm_header_result"),
                     "virtual_unserved_ms": unserved_ms,
                     "virtual_max_poll_ms": poll_ms,
                     "receiver_audio_verified": False, "receiver_sync_verified": False, "join_attempted": False})
    return {"runs": rows, "note": "Sample residuals exclude final post-pacing measurement. Completion residual compares elapsed time with full accepted duration. Legacy final_input_residual_ms includes first-block offset; use completion_residual_ms. Sender metrics only, not wire PTS or receiver/acoustic sync."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("plan", help="show the four-pair architecture without starting anything")
    route = subs.add_parser("route", help="offline split of explicit 8-channel raw PCM")
    route.add_argument("--input", type=Path, required=True)
    route.add_argument("--out-dir", type=Path, required=True)
    route.add_argument("--sample-rate", type=int, choices=RATES, default=48000)
    compare = subs.add_parser("compare", help="compare saved sender telemetry reports offline")
    compare.add_argument("reports", type=Path, nargs="+")
    test = subs.add_parser("test", help="one named, owned, standalone receiver; diagnostic tones only")
    test.add_argument("--root", type=Path,
                      default=Path.home() / "openwiim-lab/evidence/firmware/arylic-rootfs")
    test.add_argument("--master")
    test.add_argument("--receiver")
    test.add_argument("--receiver-name")
    test.add_argument("--sample-rate", type=int, choices=RATES, default=44100)
    test.add_argument("--codec", choices=("mp3","pcm"), default="mp3",
                      help="PCM uses the verified, unmodified native A31 library")
    test.add_argument("--pcm-header", choices=("native","divide10"), default="native",
                      help="opt-in PCM header-only test: declare 4410 or 4800 for actual 44100 or 48000")
    test.add_argument("--bitrate", type=int, choices=(128, 320),
                      help="MP3 bitrate only (default: 320 kbps)")
    test.add_argument("--join-mode", choices=("legacy", "modern"), default="legacy",
                      help="modern: explicitly test multiroom:JoinGroup using own lab UUID; hardware unverified")
    test.add_argument("--api-scheme", choices=("https","http"), default="https",
                      help="explicit http for older local devices; no automatic fallback")
    test.add_argument("--seconds", type=int, choices=range(1, MAX_SECONDS + 1), metavar="1..120", default=12)
    test.add_argument("--pair", choices=ROUTES, default="front")
    test.add_argument("--renderer", choices=("legacy", "precise"), default="legacy")
    test.add_argument("--pacing", choices=("relative", "absolute"), default="relative")
    test.add_argument("--sink", choices=("fifo","discard"), default="fifo",
                      help="discard skips only the local PCM FIFO copy")
    test.add_argument("--queue-frames", type=int, choices=QUEUE_CAPACITIES, default=2048,
                      help="virtual renderer capacity in stereo sample frames (larger values: precise only)")
    test.add_argument("--queue-probe", action="store_true",
                      help="observe virtual queue demand and poll gaps (precise renderer only)")
    test.add_argument("--tone-dbfs", type=int, choices=(-26, -18, -12), default=-26)
    test.add_argument("--max-volume", type=int, choices=range(1,101), metavar="1..100", default=100)
    test.add_argument("--report", type=Path)
    test.add_argument("--run", action="store_true", help="explicitly permit this one private-device join")
    args = parser.parse_args()
    if args.action == "plan":
        print(json.dumps(plan(), indent=2))
        return 0
    if args.action == "route":
        print(json.dumps(route_pcm(args.input, args.out_dir, args.sample_rate), indent=2))
        return 0
    if args.action == "compare":
        if not 1 <= len(args.reports) <= 16:
            parser.error("compare accepts at most 16 reports")
        for path in args.reports:
            if not path.is_file():
                parser.error(f"Report not found: {path}")
        print(json.dumps(compare_reports(args.reports),indent=2))
        return 0
    if args.join_mode == "modern" and args.api_scheme != "https":
        parser.error("--join-mode modern requires the local HTTPS API")
    if args.pcm_header == "divide10" and (args.codec != "pcm" or args.sample_rate not in PCM_HEADER_RATES
            or args.seconds > PCM_HEADER_MAX_SECONDS or args.tone_dbfs != -26
            or args.renderer != "precise" or args.pacing != "absolute"):
        parser.error("divide10 requires PCM 44100/48000, precise/absolute, at most 120 s, -26 dBFS")
    if args.codec == "pcm" and args.bitrate is not None:
        parser.error("--bitrate is for MP3 only")
    if args.codec == "mp3" and args.bitrate is None:
        args.bitrate = 320
    if args.queue_frames != 2048 and args.renderer != "precise":
        parser.error("--queue-frames above 2048 requires --renderer precise")
    if args.queue_probe and args.renderer != "precise":
        parser.error("--queue-probe requires --renderer precise")
    if args.run and not all((args.master, args.receiver, args.receiver_name)):
        parser.error("--run requires --master, --receiver and --receiver-name")
    if args.report and args.report.exists():
        parser.error("Report already exists; choose a fresh filename")
    result = {"version": "2.0.0-experimental", "settings": {
        k: getattr(args,k) for k in ("sample_rate","bitrate","seconds","pair","renderer","pacing","tone_dbfs","sink","queue_probe","queue_frames","codec","api_scheme","join_mode","pcm_header","max_volume")
        }, "expected_frames": args.sample_rate*args.seconds, "sender_pass": False,
        "receiver_audio_verified": False, "receiver_sync_verified": False, "join_attempted": False}
    if not args.run:
        # Offline source/fixture preparation without external traffic or firmware required.
        with tempfile.TemporaryDirectory(prefix="master-v2-prepare-") as directory:
            work = Path(directory)
            base = baseline()
            (work / "test.S").write_text(generated_assembly(base,args.sample_rate,args.bitrate,5,args.pacing,args.codec,args.pcm_header))
            (work / "renderer.c").write_text(generated_renderer(base,args.sample_rate,args.renderer,args.pacing,args.sink,args.queue_probe,args.queue_frames))
            make_tone(work / "test.pcm", args.sample_rate, args.seconds, args.tone_dbfs,args.pair)
            result["prepare_pass"] = (work / "test.pcm").stat().st_size == result["expected_frames"]*4
        report_write(args.report,result)
        print(json.dumps(result, indent=2))
        return 0 if result["prepare_pass"] else 1
    # Cooperating V2 runs cannot compete for the native fixed listener ports.
    # Stop other, older experimental masters manually before --run.
    with open(Path(tempfile.gettempdir()) / f"openwiim-master-v2-{os.getuid()}.lock", "a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with tempfile.TemporaryDirectory(prefix="master-v2-") as directory:
                run(args, Path(directory), result)
        except (Exception, KeyboardInterrupt) as exc:
            result["error_type"] = type(exc).__name__
            print("Experiment failed:", str(exc), file=sys.stderr)
        finally:
            report_write(args.report,result)
    print(json.dumps(result,indent=2))
    return 0 if result["sender_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
