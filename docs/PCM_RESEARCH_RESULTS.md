# Native PCM research findings — updated 2026-12-30

This is a consolidated, sanitized research record. It distinguishes hardware
observations, digital verification, subjective listening and open hypotheses.
The latest fixture results use Lab v0.13.5 and Master V7.4.
The subjective live listening reference is still V7.2. No vendor firmware, device
identifiers, audio, private captures or raw logs are included.

## Reproducible reference

- One Linux software master (isolated A31 native WMRM 4.2 experiment) provides a
  shared 48 kHz S16LE timeline and a separate stereo PCM payload to each of four
  WiiM hardware receivers (Ultra, two Pros and Mini).
- Modern join, wire rate marker 4800, 4 input blocks (4096 frames, nominal
  85.333 ms), 8192-frame virtual renderer (nominal 170.667 ms).
- Local stereo player audio captured via an explicit PulseAudio monitor.
  Rotation uses a fixed -18 dB trim, zero additional gain/delay, and
  sample-domain handoffs; no rejoin at rotation boundaries.
- LFE is not independently exercised by stereo rotation. The seventh logical
  speaker is part of the height pair; role 13 is a software routing assignment,
  not proof of a native WiiM Atmos/5.1.2 profile.

## Hardware evidence

| Metric | Stereo-pair rotation (2 s slots) | Individual-channel rotation (1 s slots) |
|---|---:|---:|
| Run duration | 120 s | 120 s |
| Receivers with full wire payload hash match | 4/4 | 4/4 |
| PCM frames per receiver | 5,760,000 | 5,760,000 |
| PCM bytes per receiver | 23,040,000 | 23,040,000 |
| Sample-domain handoffs | 59 | 119 |
| Sender max accepted-sample timing residual | 4.504 ms | 6.272 ms |
| Max host read completion gap | 59.740 ms | 59.966 ms |
| Largest observed per-peer TCP record availability interval | 69.563 ms | 337.118 ms |
| Common candidate media timestamp deltas (six sampled pair comparisons) | 0 ms | 0 ms |
| Virtual queue unserved frames | 0 | 0 |
| Sender stamp glitches | 0 | 0 |
| Ring backpressure events | 0 | 0 |
| Clipping | 0 | 0 |

Both references completed. The owner explicitly reported gapless-sounding
playback when rotating between receiver pairs at 35% initial receiver volume.
The subsequent individual-channel report verifies the digital path (FL, FR, C,
SL, SR, HL, HR, 119 handoffs); a separate explicit subjective listening result
for all seven individual channels has not been recorded here. Center was mapped
to its left output only in the individual test, with the right silent. This is
appropriate for a left-connected mono center and must not be interpreted as a
missing stereo channel or an independent LFE output.

Available receiver logs around the runs reported 48 kHz and no matching
underrun, XRUN or sync-lost lines. A final cache-empty line occurred at closure.
Logs can be stale, truncated or rotate. No acoustic/electrical result at the
DAC, absolute end-to-end delay, or measured inter-speaker alignment follows
from identical payload hashes or candidate sample/media timestamps.

The 337.118 ms record-availability outlier (surround pair) is particularly
worth investigating in a longer run. It is not necessarily a playback gap
or network one-way latency. A high-percentile distribution and corresponding
receiver events are more useful than treating any single maximum as audible.

The initial local monitor error was resolved by setting the system Lab
service's PULSE_SERVER to the same user's PulseAudio Unix socket.

## Earlier milestones and research limits

- A31 v4.2 native PCM and MP3 experiments are documented in
  [project status](../PROJECT_STATUS.md). WMRM 4.2 build-date-only variations
  were found across some OEM releases; identical machine code does not establish
  WMRM 4.3 implementation or compatibility across all modes.
- 48 kHz V6 live FIFO transport completed a four-peer 120 s run, followed by
  V7 latency sweeps. The 8192-frame virtual renderer removed virtual starvation
  in a short 48 kHz MP3 experiment; this is not a physical receiver buffer size.
- Candidate 4410/4800 PCM rate-marker compatibility is separate from changing
  the true 44.1/48 kHz source sample rate. Raw verified PCM is not proof of
  bit-perfect DAC output, native high-resolution group playback, or support
  for proprietary codecs.
- Offline LC3plus HR benchmarking at 2.5/5/10 ms is a separate Rust/Android
  research track. It does not show LC3plus use or negotiation by this WiiM PCM
  transport; no mixed-device shared-clock playback is yet verified.

## V7.3 night soak (historical experiment design)

See [NIGHT_SOAK.md](../NIGHT_SOAK.md). Six independent 3600-second phases
(plus joins, verification and logging) compare 4/8192, 4/8192, 2/8192, 1/8192,
4/4096 and 4/8192 (input blocks/virtual renderer frames). Optional first
phase uses stereo rotation; remaining phases use the same eight-channel
diagnostic fixture or explicit local multichannel monitor. The reference
repeat checks whether performance changes over the night. With different
sources, compare only like-for-like phases.

The scheduler is opt-in via CLI; runs are visible in the Lab. The limit
is checked before joining and approximately every 15 seconds during guarded
runs; it is not an instantaneous hardware limiter. The six-hour fixture baseline subsequently completed in six independent
sessions with all 24 payloads verified, zero virtual starvation, and three
native stamp-glitch lines. Actual eight-channel Pulse input still needs
hardware validation as a separate experiment. Six independent sessions do
not establish uninterrupted six-hour playback.

For a completed run inspect frame counts, peer hash checks, virtual starvation,
local clock diagnostics, source delivery, record-interval distributions,
receiver log coverage and any fresh XRUN/sync-lost evidence. If comparison
conditions differ, do not rank buffers solely by these metrics. Future work
includes a UI scheduler, clock adaptation/recovery, UMIK-1 acoustic measurement,
true 5.1.2 channel/bass management and Rust/Android integration.

## V7.4 / Lab 0.13.5 — split low-latency fixture soak, 2026-12-30

Owner-provided compact summaries cover the six-hour baseline and the subsequent
four-hour block A–D (four independent 3600 s successes, each preceded by a
120 s qualification; B also had one incomplete attempt). All four qualifications
passed; final phase outcomes completed. The input was the generated paced
eight-channel 48 kHz S16LE fixture, not a live TV source. Four physical WiiM
targets (Ultra, two Pros and Mini), modern join, rate marker 4800, the existing
theater routing matrix and quiet volume limit were used. All 16 successful-hour
stereo streams contained 172,800,000 frames / 691,200,000 PCM bytes each:
11,059,200,000 verified PCM bytes, with no gaps in reconstructed TCP sequence
space or reported zero receive windows. TCP overlaps were observed; this is
not proof that there were no retransmissions or lost network packets.

| Hour | Input blocks / virtual queue frames | Configured buffer sum | Sender/wire | Virtual empty events / unserved frames | Native stamp glitches | Sampled minimum queue |
|---|---|---:|---|---|---:|---:|
| A | 1 / 4096 | 106.667 ms | 4/4 verified | 0 / 0 | 0 | 3807 |
| B retry | 2 / 2048 | 85.333 ms | 4/4 verified | 0 / 0 | 0 | 1819 |
| C | 1 / 2048 | 64.000 ms | 4/4 verified | 0 / 0 | 0 | 1659 |
| D | 1 / 1024 | 42.667 ms | 4/4 verified | 4 / 232 | 1 | 749 |

C is the smallest tested starvation-free one-hour setting (75% reduction in
configured buffer sum from the nominal 256 ms reference). D is a completed
digital verification, not a starvation-free pass: 232 virtual unserved frames
are equivalent to 4.833 ms at 48 kHz, not a measured audible dropout. The summary
caps retained queue samples and preserves the final counters; the raw log is
needed to localize later events exactly. No producer ring backpressure in any
of these hour attempts.

| Hour | Max host source read gap | Max per-peer record availability interval | Largest absolute median pair capture delta | Largest absolute sampled pair capture delta |
|---|---:|---:|---:|---:|
| A | 101.742 ms | 148.156 ms | 0.707 ms | 52.367 ms |
| B retry | 96.320 ms | 133.952 ms | 0.734 ms | 83.681 ms |
| C | 94.480 ms | 138.041 ms | 0.821 ms | 103.488 ms |
| D | 96.468 ms | 111.051 ms | 0.672 ms | 64.435 ms |

All six pair comparisons in each completed hour sampled 2638 common media
records. Common candidate metadata timestamp differences were zero at the
sampled positions. Capture availability at the master is neither receiver
playout time nor one-way latency. Surround had the largest record interval in
each completed hour; this does not establish a receiver or network fault.
Receiver/host clocks and buffering can differ.

B first attempt: all peers reached 165,227,520 frames (3442.24 s), then the
native router rejected the next record for a one-record sequence/sample-index
jump on all four peers: expected index 161355 / sample 165227520, observed
161356 / 165228544, exit 86. This is a fail-closed native position discontinuity,
not a demonstrated missing audible block; the rejected payload is not
verified. Virtual starvation and producer backpressure were zero. A single
native stamp glitch occurred approximately 34 minutes earlier. Coincident
ingress experimentation is a possible load confound, not a demonstrated cause.
The clean B retry completed. Preserve the existing strict verification until
a recovery path is independently validated.

The height-pair Mini has one plausibly matching closed session for each
successful hour (3601.995–3602.034 s), reported renderer/format 48000 Hz, zero
logged underrun, ALSA XRUN and sync-lost lines. One cache-empty line occurred
per session; normal closure can cause it. Front and surround did not have
uniquely matching closed hour sessions. Center's diagnostic archive exceeded
the 64 MiB decompression limit on B retry, C and D; A's decoded archive had no
unique matching hour session. Do not treat missing logs as evidence of zero
receiver errors. Keep the decompression bound; investigate bounded selective
extraction/streaming of the requested diagnostic member and appropriate
per-member limits, rather than blindly removing safety limits.

**Latency caveat:** input prebuffer and virtual renderer capacities are not
the entire pipeline. In the successful fixture hours, the sampled maximum
published-source lead over slowest peer TCP acceptance was 54,272–57,344
frames (1.131–1.195 s); C had 57,344, D had 55,296. This is an upstream
outstanding-frame metric, not acoustic latency, and does not directly add
to the configured buffer sum. The observed fixture delivery-rate error was
approximately -1.77 to -2.35 ppm (host read completions, not physical clocks).
Identify/pin down native lead/cache/presentation behavior, then measure
physical output delay and inter-speaker alignment with a known impulse and
a shared reference; no lip-sync result has been established.

Next: keep the original 4/8192 live-player reference, and compare it with
C (1/2048) in the separate two-hour block using identical source/backend
conditions. Do not switch a production/TV default based on fixture results.
Add loss/discontinuity and buffer event timing with expected/observed
positions, monotonic time and producer/peer watermarks. Qualify intermediate
virtual queues (1536/1280 frames) separately before support or recommendation.
Measure repeatability, isolate load effects, and test actual multichannel
input and acoustic timing. Raw captures, logs, network addresses and device
identities remain private.

## Related documentation

- [Current project status](../PROJECT_STATUS.md)
- [Roadmap](../ROADMAP.md)
- [Changelog](../CHANGELOG.md)
- [Master implementation and experimental notes](https://github.com/sin7ek/openwiim-lab/blob/experiment/master-v2/docs/MASTER_V2.md)
