# Native PCM milestone — recovered source (2026-12-27)

Source recovered from the owner's actual NUC archive after the first audible Arylic WMRM 4.2 playback. See [the listening milestone and evidence](../../docs/FIRST_NATIVE_PCM_PLAYBACK.md).

- `wmrm-pcm-clocked.S`: original assembly master, with only the local IP literal and corresponding integer replaced by required build-time macros.
- `wmrm-virtual-clock-bridge.c`: original virtual PCM renderer with native host FIFO bridge, used in the successful run.
- `wmrm-virtual-clock.c`: original clock-only predecessor for comparison.

The private uploaded archive contains 86 files, including 49 Python files, 19 assembly files, 3 C files, 14 Markdown files and a shell script. All Python files parsed successfully. Original archive SHA-256: `f210048e6d5d3283485e397fbc083e692f91b6b61b66f7b38ae59ff5ddfd4c92`.

Original source SHA-256 (before parameterizing the IP):
- Assembly: `c5cbbdcad348cb6321abf67bd462f7d0de3ab9a0e3316b9f9186dfa0d5f2df25`
- PCM bridge: `b05e11d6ac0484f1dfec08abc4cd54d9bed4e5820330b0838ed7326cf8c85e7c`
- Clock-only: `9baa94a5ca05f0702153d4f9ff242c365ea16d9121d6c8ed737fc80dd1bf8f73`

## Rebuild on the NUC

Requires the locally obtained compatible MIPS/uClibc firmware libraries and a local original or authorized PCM sample named `test.pcm` (44.1 kHz, stereo S16_LE). Neither is distributed here. The following retains the compile/link pattern used during the experiment; the parameterized source has not yet been rebuilt or live-tested. Keep the known-good local executable unchanged.

```bash
cd ~/openwiim-lab/evidence/firmware
SRC="$(realpath ../../research/native-pcm-milestone)"
ROOT="$(realpath arylic-rootfs)"
# Set MASTER_IP to the actual IPv4 address of your isolated lab host.
: "${MASTER_IP:?Set MASTER_IP before building}"
MASTER_IP_LE="$(python3 -c 'import ipaddress,sys; print(hex(int.from_bytes(ipaddress.IPv4Address(sys.argv[1]).packed,"little")))' "$MASTER_IP")"

mipsel-linux-gnu-gcc \
  -mips32r2 -mabi=32 -mhard-float -O2 -fPIC -fno-stack-protector \
  -nostdlib -no-pie -Wl,-e,_start -Wl,--hash-style=sysv \
  -Wl,--dynamic-linker=/lib/ld-uClibc.so.0 \
  -Wl,--allow-shlib-undefined \
  -Wl,-rpath-link,"$ROOT/system/workdir/lib" -Wl,-rpath-link,"$ROOT/lib" \
  -Wl,--no-as-needed -L"$ROOT/system/workdir/lib" -L"$ROOT/lib" \
  "-DLAB_MASTER_IP=\"$MASTER_IP\"" "-DLAB_MASTER_IP_LE=$MASTER_IP_LE" \
  "$SRC/wmrm-pcm-clocked.S" "$SRC/wmrm-virtual-clock-bridge.c" \
  -l:libwmrm.so -l:libcrypto.so.1.1 -l:libpthread.so.0 \
  -l:librt.so.0 -l:libdl.so.0 -l:libc.so.0 -lgcc \
  -o wmrm-pcm-bridge-rebuilt
```

See the milestone note for the FIFO/native ALSA and sandbox runner. The original source includes prototype assumptions (fixed callback ABI, blocking FIFO, fixed sample format, no production lifecycle management). This is a research baseline, not a production-ready library. Old capture/replay probes and private protocol/device data remain only in the private source archive. The archive excludes the working executable, test PCM and firmware libraries.
