# First audible native PCM playback — 2026-12-27

**Milestone: confirmed by listening on a physical Arylic S50 Pro (WMRM 4.2), driven by OpenSurround on an x86 Debian NUC.** This is an experimental compatibility result, not a completed native implementation or a claim of bit-perfect or synchronized playback.

## What worked

- Owner-provided Arylic A31 firmware release 20220427, version 4.6.415145, contains a MIPS32 little-endian/uClibc WMRM 4.2 library. QEMU user-mode successfully initializes it, runs its TCP clock and control servers, and shuts it down.
- The master advertises its own OpenSurround identity (not a copied hardware identity). A real receiver logs in, is added to the master, receives the identity and playback sync messages, and opens the stream connection.
- Control TCP 25012, clock TCP 24012, stream TCP 26001.
- PCM input: signed 16-bit little-endian, 44.1 kHz, stereo (176400 bytes/s); normal WMRM sound write interface, not a replay of recorded control packets.
- A monotonic-clock-backed virtual local renderer and a native host audio FIFO bridge replace the initial dummy renderer; the owner confirmed recognizable playback on headphones connected to the NUC.
- The same bridge/master was used with the Arylic S50 Pro as receiver. The owner confirmed that it played music, albeit very quietly. The accompanying console log confirms accepted clock, control and stream connections, PCM codec, first stream send, successful writes, clean stop and master exit code 0.

## Sanitized evidence, last successful NUC run

| Observation | Result |
|---|---|
| Master library | LINKPLAY WMRM v4.2, compiled Apr 27 2022 |
| Receiver type / firmware | WiiMu-A31 / 4.6.415145 |
| Receiver login volume / mute | 10 / 0 |
| Advertised master volume | 5 |
| Identity / slave registration | callback OK; slave added |
| Stream connection | accepted before start |
| Selected codec | `compress_algrithom pcm` |
| Audio format | 4 bytes per sample frame, 44100 Hz |
| Sync | status 1; leadtime 800 ms |
| First send | 2104 bytes |
| Virtual renderer | 2048-frame capacity; sustained writes, e.g. 576 frames, queued near 2000 |
| Native ALSA | S16_LE / stereo / 44100 Hz |
| PCM write | OK |
| Stop | status 10; stream sender stopped |
| Master exit | 0 |
| Host audio | one underrun reported after shutdown |
| Audible network output | confirmed by owner; very quiet |

The earlier WiiM Mini WMRM 4.3 subversion 7 test produced pops/short beeps, not recognizable music. Its capture confirms transport activity, not successful decoding. Simply selecting MP3 did not establish a real MP3 test: the stream still reported PCM. Do not conclude that all 4.3 receivers reject PCM from this one test.

## Preserve the exact working local artifacts

The working executable is `evidence/firmware/wmrm-pcm-bridge` on the NUC. The original assembly/C sources were recovered from the owner's private archive after the initial report; see [recovered source and build instructions](../research/native-pcm-milestone/README.md). The assembly IP is parameterized in the public copy. The embedded PCM and original executable are not in this public repository; do not overwrite the working executable when testing gain or a different receiver. Keep a private local snapshot, including the actual C/assembly sources, build commands, exact input, and executable hashes:

```sh
cd ~/openwiim-lab/evidence/firmware
SNAP="$HOME/openwiim-lab/evidence/first-native-pcm-success"
mkdir -p "$SNAP"
chmod 700 "$SNAP"
for f in wmrm-pcm-bridge wmrm-pcm-bridge.S wmrm-pcm-clocked.S test.pcm; do
  [ ! -f "$f" ] || cp -pn -- "$f" "$SNAP/"
done
# Include the actual locally used virtual-renderer/bridge C source(s).
find . -maxdepth 1 -type f -name '*.c' -exec cp -pn -- {} "$SNAP/" \;
(cd "$SNAP" && sha256sum -- * > SHA256SUMS)
```

The snapshot is for the owner's private laboratory only. Do not publish the vendor firmware, executable containing the embedded audio, raw captures, or private network/device identifiers. The source named above may differ from the actual source filename; inspect the original build command before archiving.

## Reproduction notes

The observed assembly probe uses `wmrm_init`, `wmrm_update`, waits for a slave, configures `compress_algrithom=pcm`, initializes with parameters `1,2,44100,2,0,0`, feeds up to 4096 bytes per write with partial-write handling and time-based pacing, then stops via `wmrm_sound_deinit` and `wmrm_deinit`. Identity callback supplies a 748-byte node record with the master's own name, synthetic UUID, version and volume. Local IP callback supplies the configured local IP. Slave notification callback acknowledges the observed add event. The virtual renderer models a 2048-frame queue draining at 44.1 kHz against CLOCK_MONOTONIC; status reports queued and free frames. The native host bridge sends the renderer's stereo PCM to a FIFO read by native ALSA, avoiding the MIPS ALSA ioctl incompatibility under QEMU user-mode.

The successful host wrapper, with user-local firmware already extracted and executable built, was:

```sh
cd ~/openwiim-lab/evidence/firmware
ROOT="$(realpath arylic-rootfs)"
QEMU="$(realpath "$(command -v qemu-mipsel)")"
BRIDGE="$(mktemp -d)"
mkfifo "$BRIDGE/audio.fifo"
timeout 75s sh -c 'exec aplay -D plughw:0,0 -t raw -f S16_LE -c 2 -r 44100 < "$1"' sh "$BRIDGE/audio.fifo" &
PLAYER=$!
timeout 65s bwrap --unshare-all --share-net --die-with-parent --new-session \
  --ro-bind "$ROOT" /guest --ro-bind "$QEMU" /qemu-mipsel \
  --ro-bind "$(realpath wmrm-pcm-bridge)" /probe \
  --bind "$BRIDGE" /pcm-bridge --proc /proc --dev /dev \
  --tmpfs /tmp --dir /var/run -- /qemu-mipsel -L /guest \
  -E LD_LIBRARY_PATH=/guest/system/workdir/lib:/guest/lib /probe
echo "Master exit code: $?"
wait "$PLAYER"
rm -f "$BRIDGE/audio.fifo"
rmdir "$BRIDGE"
```

Use a dedicated test receiver and isolated lab LAN; the wrapper shares the host networking namespace and the library listens on all interfaces. Join only the owned receiver. Use original or locally authorized test audio; no test music is included.

## Next experiments

1. Replay the same successful test with receiver volume initially 25–30% rather than 10%, leaving the PCM and master binary unchanged. Read back the volume before and after the group join. If it gets reset near 5%, investigate group volume behavior separately. Do not change multiple variables at once.
2. Measure the input PCM peak and RMS; if needed prepare a separate level-matched test input without clipping, then build a separate executable. Preserve the baseline.
3. Compare the older WMRM 4.2 receiver and the newer 4.3 Mini, using the same clock, PCM, volume and source, and record a new trace for the successful Arylic session.
4. Quantify sync between receivers and then investigate channel-selective delivery for OpenSurround. A successful stereo multiroom stream does not yet demonstrate independent surround channels.

This note records observed behavior and owner listening reports. The exact working source files are preserved in the private source archive, and the recovered public source baseline is linked above. Audio-level/sync measurements remain outstanding. No vendor firmware or music is distributed here.
