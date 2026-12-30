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
A scheduler stall keeps the original absolute timeline. Up to two overdue
blocks may be processed promptly; a longer stall counts skipped slots,
clears stale queued PCM, and requires a fresh prebuffer. A recovered late
block is not a clean deadline. An optional shared-phase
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
and correction metrics. The new report distinguishes runtime discards from
a normal shutdown flush, and reports total scheduled/output frames, skipped
and recovered deadline slots and processing wall/CPU time. A continuity pass
requires exact scheduled output frames (including startup silence), observed
input, one connection, no unexpected disconnect, post-start silence,
underrun/overrun, runtime discard, incomplete byte or missed block. The
historical strict `pass` additionally requires no late blocks; a clean
`continuity_pass` does not mean end-to-end playback was uninterrupted.
The pacing/PCM engine is measured only locally, not at a speaker.

## NUC loaded-run pacing fix (2026-12-30)

The owner's 30-second adaptive loopback during an ongoing other experiment
received 1,440,960 frames but rendered 1,224,480 plus 2,400 initial silent
frames, with 422 overruns and 370 late blocks. The old scheduler reset its
next deadline after a delay >10 ms, reducing effective output throughput.
The queue servo hit its ±500 ppm limit; the roughly 15% deficit is not a small
audio clock mismatch. CPU contention versus processing cost was not yet
isolated. The revised path preserves the sample-slot timeline and fuses
channel mapping, gain and optional interpolation. `--engine auto` uses NumPy
if importable, else the dependency-free standard library implementation;
`--engine stdlib` / `--engine numpy` select explicitly. The vectorized
path retains the reference S16 rounding and a shared fractional phase.
No packages are installed by the tool. Repeat the test on the NUC both
during and after the other experiment, with correction off and adaptive,
and the same 40/200 ms buffer. Keep receiver playback disabled. Compare
`avg_process_cpu_ms`, `max_process_wall_ms`, `max_late_ms`,
`missed_blocks`, `catchup_blocks`, `runtime_discarded_frames` and
`continuity_pass` instead of treating 500 ppm saturation as measured drift.
The queue-occupancy servo is still experimental; if stable with correction
off, do not enable it without an actual long-duration source-clock test.

### NUC A/B confirmation (2026-12-30)

The owner supplied two 30 s, 48 kHz, six-to-eight-channel, NumPy loopback
reports (discard destination, 40/200 ms input buffers). Both processed all
3,000 scheduled blocks and produced exactly 1,440,000 output frames
including startup silence (40 ms off; 50 ms adaptive). Both reported zero
underruns, overruns, runtime discards, post-start silent frames, missed,
late or catch-up blocks. Maximum queue occupancy was 50 ms. Shutdown
flushed 2,400 queued frames in each run, not runtime losses. Average
per-block processing CPU time was 0.258 ms off / 0.597 ms adaptive (about
2.6% / 6.0% of one core's 10 ms budget, excluding other work); maximum
scheduler lateness was 5.053 / 6.498 ms. The adaptive peak was 19.257 ppm.
This confirms local timeline/queue continuity, not real independent clock
correction, bit-perfect payloads, physical playout or A/V latency.
Whether the other soak was still running during this comparison is not
independently verified.

### Independent source-clock and jitter experiment

The loopback fixture now supports a deliberate source-rate offset
(`--clock-ppm`, faster positive, slower negative) and deterministic
delivery jitter (`--jitter-ms` delays every 17th block). The fixture still
binds localhost only and never plays to a real device. Five-minute virtual
tests at ±250 ppm, 6 ms jitter, and 40/80 ms queues demonstrate the expected
over/underrun with correction disabled and uninterrupted queue operation
with adaptive correction. The virtual test exercises buffer/servo logic,
not wall-clock scheduling; a 5 s actual loopback smoke test also passed.

Run each polarity with both modes (4 x 300 s plus setup):

```bash
mkdir -p ~/ingress-clock-results
for PPM in -250 250; do
  for MODE in off adaptive; do
    python3 -m openwiim_lab.pcm_ingress fixture \
      --port 4011 --seconds 320 --clock-ppm "$PPM" --jitter-ms 6 &
    PID=$!
    sleep 1
    if kill -0 "$PID" 2>/dev/null; then
      python3 -m openwiim_lab.pcm_ingress tcp \
        --host 127.0.0.1 --port 4011 --seconds 300 \
        --prebuffer-ms 40 --max-buffer-ms 80 --engine auto \
        --clock-correction "$MODE" \
        --report "$HOME/ingress-clock-results/${PPM}ppm-${MODE}-$(date +%s).json" || true
    fi
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
  done
done
```

With ±250 ppm the source gains or loses 3,600 frames (75 ms) over 300 s.
An 80 ms cap with 40 ms startup intentionally challenges the uncorrected
queue. Do not treat a failed off run as an application crash. Compare
`mean_active_correction_ppm`, `effective_consumption_ppm` (consumed vs
rendered frames), the active pre-consumption `render_queue_*_frames`
range and last sample, `runtime_discarded_frames`, underruns/overruns and
continuity. The signed active correction survives shutdown in the report;
the instantaneous `correction_ppm` resets on disconnect. A real separate
hardware source and actual render latency are still untested.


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
