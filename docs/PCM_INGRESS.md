# OpenSurround PCM ingress — experimental branch

This opt-in CLI adds an independent input adapter to OpenWiiM Lab. It uses
the existing V7 multichannel Pulse monitor, without changing the Master
transport, Web API, saved groups or firmware. It is not a permanent playback
service yet. Keep the existing Lab/soak checkout unchanged until the tests are
finished. Only a separate worktree is required for the offline test.

## Fixed-format contract

The TCP client targets a private numeric IPv4 address (or localhost), port
4010 by default. It expects continuous interleaved S16LE 48 kHz PCM, with the
input slot order explicitly configured. The MIT-licensed
[vim3l-earc](https://github.com/rafaelmosquim/vim3l-earc) bridge by Rafael
Mosquim is the reference for six-channel raw TCP, not vendored source.
Its documented order is FL FR FC LFE SL SR. The local logical output is
FL FR C LFE SL SR HL HR, with unused channels zero-filled. No automatic
upmix or Atmos decoding. For 7.1 inputs the two rear channels must be
explicitly discarded or separately mapped by a future layout-aware router;
never assume they are heights.

The existing producer must supply **decoded PCM only**. TCP has no format
header, authentication, rate or channel negotiation. A heuristic check for
aligned IEC61937 sync words latches a mute/failure; it may miss unsupported
formats and can false-positive on PCM. It is not a safety guarantee or codec
detector. Verify the source format, CDS, mapping and format transitions
before connecting amplifiers. Use exclusively on a trusted isolated LAN.
Do not expose a raw bridge port to the internet.

Input defaults to a 40 ms prebuffer, 200 ms bounded queue and 10 ms output
blocks. Overflow discards stale frames instead of accumulating latency;
underrun/connection loss produces silence and waits for prebuffer again.
The report quantifies discontinuities; reconnection is not gapless.
A scheduler stall does not trigger a catch-up burst. An optional shared-phase
linear interpolation servo adjusts consumption up to ±500 ppm based on
smoothed queue occupancy. It is off by default, is not a high-quality ASRC
or an acoustic sync measurement, and must be compared against no correction.
It may interact with Pulse/V7 resampling. The same phase is used for all
channels. The TCP queue and Pulse buffering are additional to the V7 buffers.

## Offline / loopback test now

From an independent checkout, with no speakers or existing Lab service used:
```bash
cd ~/openwiim-lab
git fetch origin experiment/pcm-ingress
git worktree add ~/openwiim-ingress origin/experiment/pcm-ingress
cd ~/openwiim-ingress
python3 -m unittest discover -s tests -p test_pcm_ingress.py -v
```

Terminal A:
```bash
cd ~/openwiim-ingress
python3 -m openwiim_lab.pcm_ingress fixture --port 4010 --seconds 30
```
Terminal B:
```bash
cd ~/openwiim-ingress
python3 -m openwiim_lab.pcm_ingress tcp \
  --host 127.0.0.1 --port 4010 --seconds 20 \
  --prebuffer-ms 100 --report ~/ingress-loopback.json
```
Select another unused local TCP port in both commands if needed. The fixture
binds only loopback, serves low-amplitude independent synthetic test signals
and exits. No player receives them by default; the consumer discards samples.
The report path must not exist. During the run, aggregate counters print to
stderr every five seconds. At exit, JSON includes rendered and consumed frames,
startup/total/post-start silence, queue size/max, overflow/underrun, discarded
frames (including the normal final queue flush), connection events, pacing
and correction metrics. A passing run requires observed input, only one
connection, no unexpected disconnect or post-start silence, no underruns,
overruns, incomplete bytes from a broken connection or large scheduler
stalls. It is a digital test, not a physical audio verification.

## Pulse integration (after the ongoing soak and with no TV use)

The TCP adapter is manually started only. The existing V7 server can stay
on main; there is no need to change it. Ensure Pulse belongs to the same
local user (set PULSE_SERVER if needed) and the null sink exists with the
exact format/map:

```bash
pactl list sources short
# Only create it if not already present:
pactl load-module module-null-sink sink_name=openwiim_8ch \
  format=s16le rate=48000 channels=8 \
  channel_map=front-left,front-right,front-center,lfe,side-left,side-right,aux0,aux1
```

Use a dedicated route; no other application should be feeding that null
sink during an eARC test. The adapter verifies its name, driver, native sample
specification and channel map via pactl JSON. It refuses to open a different
sink. Output is via pacat with explicit mapping and no remix, a requested 20 ms
latency (not measured), and a bounded write timeout. The local Pulse backend
and physical receiver playback still require NUC validation.

Restart the loopback fixture as above; then, with the TV and other profiles
inactive and receiver volume low, exercise Pulse only:
```bash
python3 -m openwiim_lab.pcm_ingress tcp \
  --host 127.0.0.1 --seconds 20 --prebuffer-ms 100 \
  --pulse --confirm --gain-db -18 --report ~/ingress-pulse.json
```

For a physical test start a separate Lab V7 Live PCM / 8-channel Pulse monitor
session using `openwiim_8ch.monitor`, rotation off. Ensure only the intended
standalone devices join. Use source gain conservatively (adapter and Lab
trims are cumulative). First confirm the reference 120-second configuration
and inspect wire and log summaries. Then test the measured low-latency
configuration. To use the Khadas, replace localhost with its private IP and
ensure its existing bridge is emitting fixed 6-channel PCM before opting in.
No credentials, updates, CEC actions, automated grouping or firmware flashing.

## Other sources (Plex and ALSA)

For Plex HTPC running on the NUC, configure decoded (not passthrough) multichannel
PCM output to the dedicated Pulse sink; Plex client compatibility and audio/video
offset adjustment still need an actual test. The existing monitor can be reused
without the TCP adapter. A conventional 5.1 Pulse sink or application can use a
remap sink targeting just the first six roles of the eight-channel sink. Verify
channel order with a user-owned multichannel fixture, not with a film first.

The `convert` command maps fixed-format raw PCM from stdin to stdout, without
pacing or sample-rate conversion. This is a utility for future ALSA/USB, local
file and other adapters; it does not automatically control external programs.
Example for a user-owned six-channel S16LE/48k PCM file:
```bash
python3 -m openwiim_lab.pcm_ingress convert --gain-db 0 \
  < input-6ch.s16le > mapped-8ch.s16le
```

## Next milestones

- Real Khadas/Pulse integration, clock correction vs no correction and
  independent channel ID tests.
- Sample-position/time metadata and supported-format control protocol, including
  source clock discontinuities and signal lock. In a later framed mode, a decoder
  fault or missing format metadata must explicitly mute.
- Shared Rust ingress/transport engine, timestamped RTP/UDP and LC3plus HR
  research, sample-accurate high-quality ASRC and actual source-to-DAC latency.
- Plex pause/seek/video offset, eARC CEC source/volume, exclusive source
  selection, graceful handback to native TV mode; then authenticated UI control.
- Preserve layout metadata for 7.1/5.1.2 and independent bass management. Dolby
  MAT/object rendering is separate and not supplied by an eARC receiver chip.

See [hardware feasibility](EARC_HARDWARE.md).
