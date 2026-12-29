# Master V4 — bounded live input and per-channel DSP

V3.0.1 hardware milestone: four streams, 48 kHz S16 PCM, 120 s
continuous and sequence, every payload SHA-256 verified. V4 reuses the native
A31 carrier, clock, per-peer sequence/position/header validation, and socket
substitution. No receiver firmware change. V4 has not yet been hardware-tested.

## Input and gain/delay

The sole input contract is eight interleaved **signed 16-bit little-endian,
48,000 Hz** channels: FL FR C LFE SL SR HL HR. Each source must provide the
whole selected duration (8–120 s in multiples of eight). No automatic resampling,
Dolby decoding, surround upmix, or guessing of channel layouts. WAV/FLAC uses
ffmpeg's decoded channel order; a normal 7.1 file may instead contain rear
channels, not heights. Explicitly map them upstream. Higher bit depth files
are converted to S16. Gain -60..+12 dB, delay 0..250 ms per channel; default
unity and zero delay. Delay inserts initial silence and truncates the tail
at the session boundary. Clipping is counted, not hidden. Check volume first;
external audio may be full scale.

Use Lab V0.10.0 Audio Tests / Master V4, choose source and gains/delays.
File/FIFO basenames live under the displayed audio-inputs directory (usually
~/openwiim-lab/data/audio-inputs). Existing groups must be removed manually;
playback state alone no longer prevents a join. An active standalone player's
audio may be replaced. No automatic volume increase.

## Live FIFO example with an original diagnostic stream

On the NUC:
```bash
mkdir -p ~/openwiim-lab/data/audio-inputs
mkfifo ~/openwiim-lab/data/audio-inputs/live.pcm
```

Start the producer in another terminal before initiating the UI test. This
example produces silence for transport verification (not music or an acoustic test):
```bash
ffmpeg -nostdin -re -f lavfi -i anullsrc=r=48000:cl=7.1 \
  -t 16 -c:a pcm_s16le -f s16le -y ~/openwiim-lab/data/audio-inputs/live.pcm
```
Then select V4 / Live PCM FIFO / live.pcm / 16 seconds and start.
An OpenSurround producer must emit the stated eight-channel order instead.
The FIFO writer can block while the master builds. The master opens it only
after grouping, buffers at least 32768 frames (~683 ms), then releases audio.
The host appends immutable per-pair blocks and publishes the common fully
written byte offset using a sparse readiness file. The shim verifies framing
and original carrier before replacing PCM and refuses data beyond that offset.
Starvation or early EOF aborts; no invented filler samples, loop, or reconnect.
The session is still bounded, not an always-on live service. No network listener
is introduced.

## CLI
Use a V3-style local JSON configuration with optional source, gain_db[8],
delay_ms[8]; V4 test defaults to diagnostic signal. Use --input for raw/media/local
FIFO or stdin (-). For example:
```bash
python3 tools/master-v4.py plan --config config.json
python3 tools/master-v4.py test --run --config config.json --input /path/to/eight.wav
```
The second example requires source=media in config.json.
Local evidence captures contain transmitted audio; keep private. Sender passes
only on complete native lifecycle and complete source; the Lab additionally
compares PCAP hashes. Neither proves physical output or acoustic sync.

## Next
Measure acoustic delay with UMIK-1, then use measured per-channel delay values.
Unbounded sessions, source-clock drift compensation and live HDMI/Dolby ingest
remain separate research tasks.
