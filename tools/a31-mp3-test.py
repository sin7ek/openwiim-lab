#!/usr/bin/env python3
"""Isolated A31 stereo MP3 experiment; never writes the user's firmware tree."""
import argparse
import array
import base64
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

EXPECTED = "88cc9120f3c719b98d880694ca1c49679aea5157e3020007bd64d4e7035bb0e2"
RESET = 0x175A0
OLD = bytes.fromhex("9c0020ae")  # sw zero,156(s1)
RATE = 44100
SECONDS = 12


def sha(data):
    return hashlib.sha256(data).hexdigest()


def patch(data):
    if sha(data) != EXPECTED or data[RESET:RESET+4] != OLD:
        raise ValueError("Unexpected A31 ELF; refusing to modify even a temporary copy")
    # Keep configured encoder=1 across Server::Start. Do not patch fallback,
    # transport, clock, identity, security, format fields, or executable code elsewhere.
    return data[:RESET] + bytes(4) + data[RESET+4:]


def make_pcm(path, tone_dbfs=-26, sample_rate=RATE):
    if sample_rate not in (44100, 48000):
        raise ValueError('unsupported sample rate')
    if tone_dbfs not in (-26, -18, -12):
        raise ValueError('unsupported diagnostic level')
    peak = round(32767 * 10 ** (tone_dbfs / 20))
    out = array.array("h")
    for i in range(sample_rate * SECONDS):
        t = i / sample_rate
        fade = min(1.0, t * 10, (SECONDS - t) * 10)
        # Non-musical stereo diagnostic sine tones, bounded peak.
        amp = peak * fade
        out.extend((round(amp * math.sin(2*math.pi*440*t)),
                    round(amp * math.sin(2*math.pi*660*t))))
    if sys.byteorder != "little":
        out.byteswap()
    path.write_bytes(out.tobytes())


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unexpected baseline assembly; refusing generated build")
    return text.replace(old, new)


def assembly(text, bitrate, master_volume=5, sample_rate=RATE, pacing='relative', codec='mp3'):
    if codec not in ('mp3', 'pcm'):
        raise ValueError('unsupported codec')
    if sample_rate not in (44100, 48000):
        raise ValueError('unsupported sample rate')
    if pacing == 'absolute':
        text = replace_once(text, '''    li $t0,1000000
    multu $v0,$t0
    mflo $t1
    li $t0,176400
    divu $t1,$t0
    mflo $a0

    lw $25,%call16(usleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)''', '''    move $a0,$v0
    lw $25,%call16(lab_pace)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bltz $v0,failed
    nop''')
    elif pacing == 'relative':
        text = replace_once(text, '    li $t0,176400', f'    li $t0,{sample_rate * 4}')
    else:
        raise ValueError('unsupported pacing mode')
    text = replace_once(text, '    .word 1,2,44100,2,0,0', f'    .word 1,2,{sample_rate},2,0,0')
    if not 0 <= master_volume <= 100:
        raise ValueError('unsupported master volume')
    text = replace_once(text, '    .org node+204\n    .word 5', f'    .org node+204\n    .word {master_volume}')
    if codec == "mp3":
        text = replace_once(text, '.asciz "pcm"', '.asciz "mp3"')
        text = replace_once(text, '    la $a0,pcm_params',
        '''    la $a0,bitrate_key
    la $a1,bitrate_value
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bnez $v0,failed
    nop
    la $a0,pcm_params''')
        text = replace_once(text, 'codec_value:\n    .asciz "mp3"',
        f'codec_value:\n    .asciz "mp3"\nbitrate_key:\n    .asciz "max_bitrate"\nbitrate_value:\n    .asciz "{bitrate}"')
    # Observe the real global mode after stream startup/writes, not just config return.
    # A mismatch is a failed experiment, not evidence that output is MP3.
    text = replace_once(text, 'playback_done:\n',
        '''playback_done:
    lw $t0,%got(g_wmrm_instance)($gp)
    lw $t1,156($t0)
    li $t2,1
    beq $t1,$t2,encoder_one
    nop
    li $a0,1
    la $a1,encoder_other_msg
    li $a2,21
    li $v0,4004
    syscall
    b encoder_checked
    nop
encoder_one:
    li $a0,1
    la $a1,encoder_one_msg
    li $a2,15
    li $v0,4004
    syscall
encoder_checked:
''')
    text = replace_once(text, 'write_ok:\n', '''encoder_one_msg:
    .ascii "ENCODER MODE 1\\n"
encoder_other_msg:
    .ascii "ENCODER MODE NOT ONE\\n"
write_ok:
''')
    if codec == "pcm":
        text = replace_once(text, "    li $t2,1\n    beq $t1,$t2,encoder_one",
                            "    li $t2,0\n    beq $t1,$t2,encoder_one")
        text = replace_once(text, "    li $a2,21\n    li $v0,4004\n    syscall\n    b encoder_checked",
                            "    li $a2,22\n    li $v0,4004\n    syscall\n    b encoder_checked")
        text = replace_once(text, 'ENCODER MODE 1\\n', 'ENCODER MODE 0\\n')
        text = replace_once(text, 'ENCODER MODE NOT ONE\\n', 'ENCODER MODE NOT ZERO\\n')
    return text


def api(ip, command):
    # Local device only, self-signed WiiM certificate.
    with urllib.request.urlopen(f"https://{ip}/httpapi.asp?command={command}",
        context=ssl._create_unverified_context(), timeout=5) as response:
        return response.read(65536).decode()


def preflight(ip, name):
    s = json.loads(api(ip, "getStatusEx"))
    p = json.loads(api(ip, "getPlayerStatusEx"))
    names = {name, base64.b64encode(name.encode()).decode()}
    if s.get("DeviceName") not in names:
        raise RuntimeError("Unexpected DeviceName; verify receiver IP and name")
    if str(s.get("group")) != "0" or p.get("status") != "stop":
        raise RuntimeError("Receiver must be standalone and stopped")
    volume = int(p["vol"])
    if not 0 <= volume <= 100 or str(p.get("mute")) != "0":
        raise RuntimeError("Receiver muted or invalid volume; set volume manually and unmute")
    print(f"Preflight PASS: named receiver standalone, stopped, volume={volume}%", flush=True)
    return volume



# Append to the generated virtual-clock C source, not the baseline file.
ABSOLUTE_PACER = r'''
/* Sample-count deadline pacing, using the same monotonic clock as renderer.
 * Start after the first successful write. Account for time spent in later
 * writes and scheduler delays instead of adding a relative sleep each time.
 */
int lab_pace(unsigned bytes)
{
    static int started;
    static struct timespec origin;
    static unsigned long long frames;
    struct timespec now;
    if ((bytes & 3) || clock_gettime(1, &now) != 0) return -1;
    if (!started) { origin = now; started = 1; }
    frames += bytes / 4;
    unsigned long long due_us = frames * 1000000ULL / RATE;
    for (int attempt = 0; attempt < 100; ++attempt) {
        if (clock_gettime(1, &now) != 0) return -1;
        long long elapsed = ((long long)now.tv_sec - origin.tv_sec) * 1000000LL
                          + ((long long)now.tv_nsec - origin.tv_nsec) / 1000LL;
        if (elapsed < 0) return -1;
        if ((unsigned long long)elapsed >= due_us) return 0;
        unsigned long long left = due_us - (unsigned long long)elapsed;
        usleep(left > 20000 ? 20000U : (unsigned)left);
    }
    return -1;
}
'''

def run(args, work, root, src):
    master = ipaddress.IPv4Address(args.master)
    target = ipaddress.IPv4Address(args.receiver)
    if not master.is_private or not target.is_private or master == target:
        raise ValueError("Specify distinct private IPv4 addresses")
    paths = {tool: shutil.which(tool) for tool in
             ("mipsel-linux-gnu-gcc", "qemu-mipsel", "bwrap", "timeout")}
    missing = [k for k,v in paths.items() if not v]
    if missing:
        raise RuntimeError("Missing NUC tools: " + ", ".join(missing))
    current_volume = preflight(str(target), args.receiver_name)
    master_volume = current_volume if args.master_volume is None else args.master_volume
    # No explicit volume API writes; group negotiation advertises this volume.
    asm = work / "test.S"
    asm.write_text(assembly((src / "wmrm-pcm-clocked.S").read_text(), args.bitrate, master_volume, args.sample_rate, args.pacing))
    bridge_source = work / 'virtual-clock.c'
    bridge_text = replace_once((src / 'wmrm-virtual-clock-bridge.c').read_text(), '#define RATE 44100U', f'#define RATE {args.sample_rate}U')
    if args.pacing == 'absolute':
        bridge_text += ABSOLUTE_PACER
    bridge_source.write_text(bridge_text)
    make_pcm(work / "test.pcm", args.tone_dbfs, args.sample_rate)
    print(f'Diagnostic peak {args.tone_dbfs} dBFS; sample rate {args.sample_rate} Hz; requested bitrate {args.bitrate} kbps; pacing {args.pacing}; advertised master volume {master_volume}%', flush=True)
    guestlib = root / "system/workdir/lib"
    syslib = root / "lib"
    exe = work / "probe"
    subprocess.run([paths["mipsel-linux-gnu-gcc"], "-mips32r2", "-mabi=32",
        "-mhard-float", "-O2", "-fPIC", "-fno-stack-protector", "-nostdlib",
        "-no-pie", "-Wl,-e,_start", "-Wl,--hash-style=sysv",
        "-Wl,--dynamic-linker=/lib/ld-uClibc.so.0",
        "-Wl,--allow-shlib-undefined", f"-Wl,-rpath-link,{guestlib}",
        f"-Wl,-rpath-link,{syslib}", "-Wl,--no-as-needed",
        f"-L{guestlib}", f"-L{syslib}", f'-DLAB_MASTER_IP="{master}"',
        f"-DLAB_MASTER_IP_LE={int.from_bytes(master.packed,'little')}",
        str(asm), str(bridge_source),
        "-l:libwmrm.so", "-l:libcrypto.so.1.1", "-l:libpthread.so.0",
        "-l:librt.so.0", "-l:libdl.so.0", "-l:libc.so.0", "-lgcc",
        "-o", str(exe)], cwd=work, check=True)
    print("Build PASS", flush=True)
    bridge = work / "bridge"
    bridge.mkdir()
    fifo = bridge / "audio.fifo"
    os.mkfifo(fifo)
    # Drain native renderer FIFO without playing sound on the NUC.
    reader = subprocess.Popen(["cat", str(fifo)], stdout=subprocess.DEVNULL)
    proc = None
    joined = False
    try:
        cmd = [paths["timeout"], "65s", paths["bwrap"], "--unshare-all",
            "--share-net", "--die-with-parent", "--new-session",
            "--ro-bind", str(root), "/guest", "--ro-bind",
            str(Path(paths["qemu-mipsel"]).resolve()), "/qemu-mipsel",
            "--ro-bind", str(exe), "/probe", "--ro-bind",
            str(work / "overlay"), "/overlay", "--bind", str(bridge), "/pcm-bridge",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--dir", "/var/run", "--", "/qemu-mipsel", "-L", "/guest",
            "-E", "LD_LIBRARY_PATH=/overlay:/guest/system/workdir/lib:/guest/lib", "/probe"]
        print("Starting isolated master. Only join the designated test receiver.", flush=True)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", bufsize=1)
        ready = threading.Event()
        observed = set()
        def relay():
            for line in proc.stdout:
                print(line, end="", flush=True)
                for marker in ("WMRM INIT OK", "ENCODER MODE 1", "ENCODER MODE NOT ONE", "PCM WRITE OK"):
                    if marker in line:
                        observed.add(marker)
                if "WMRM INIT OK" in line:
                    ready.set()
        thread = threading.Thread(target=relay, daemon=True)
        thread.start()
        if not ready.wait(8):
            raise RuntimeError("Master init not observed; no join sent")
        time.sleep(2)
        latest_volume = preflight(str(target), args.receiver_name)
        if args.master_volume is None and latest_volume != current_volume:
            raise RuntimeError("Receiver volume changed during build; rerun to match the new volume")
        if proc.poll() is not None:
            raise RuntimeError("Master exited before join")
        response = api(str(target), f"ConnectMasterAp:JoinGroupMaster:eth{master}:wifi0.0.0.0")
        joined = True
        print("JOIN response:", response[:100], flush=True)
        time.sleep(4)
        try:
            player = json.loads(api(str(target), "getPlayerStatusEx"))
            print("RECEIVER DURING TEST:", json.dumps({k: player.get(k) for k in ("status", "vol", "mute")}), flush=True)
        except Exception as exc:
            print("RECEIVER STATUS POLL FAILED:", type(exc).__name__, flush=True)
        rc = proc.wait(timeout=65)
        thread.join(timeout=3)
        print("MASTER EXIT:", rc)
        if rc or "PCM WRITE OK" not in observed or "ENCODER MODE 1" not in observed:
            raise RuntimeError("Master/write/encoder-mode validation failed")
        print("MODE/WRITE PASS (not proof of MP3 wire data or audible playback)")
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        reader.terminate()
        reader.wait()
        if joined:
            print("Check receiver group status; ungroup manually in WiiM Home if needed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("evidence/firmware/arylic-rootfs"))
    parser.add_argument("--master")
    parser.add_argument("--receiver")
    parser.add_argument("--receiver-name", default="Buiten")
    parser.add_argument("--bitrate", type=int, choices=[128, 320], default=128)
    parser.add_argument("--sample-rate", type=int, choices=[44100, 48000], default=44100)
    parser.add_argument("--pacing", choices=["relative", "absolute"], default="relative", help="experimental sample-count monotonic deadlines")
    parser.add_argument("--tone-dbfs", type=int, choices=[-26, -18, -12], default=-26)
    parser.add_argument("--master-volume", type=int, choices=range(101), metavar="0..100", default=None, help="override advertised group volume (default: receiver current volume)")
    parser.add_argument("--run", action="store_true", help="explicitly permit private LAN join/playback")
    parser.add_argument("--control", action="store_true", help="use unmodified temporary library with same MP3 setting")
    args = parser.parse_args()
    root = args.root.resolve()
    data = (root / "system/workdir/lib/libwmrm.so").read_bytes()
    modified = patch(data)
    if args.run and not (args.master and args.receiver):
        parser.error("--run requires --master and --receiver")
    src = Path(__file__).resolve().parent.parent / "research/native-pcm-milestone"
    with tempfile.TemporaryDirectory(prefix="a31-mp3-") as directory:
        work = Path(directory)
        overlay = work / "overlay"
        overlay.mkdir()
        (overlay / "libwmrm.so").write_bytes(data if args.control else modified)
        print("SHA guard PASS; original unchanged; temporary overlay only.")
        print("Control (unmodified)" if args.control else "Experimental reset suppression")
        if args.run:
            run(args, work, root, src)
        else:
            print("Offline preparation only; use --run for hardware test.")


if __name__ == "__main__":
    main()

