# Native PCM research findings — 2026-12-29

This is a consolidated, sanitized research record. It distinguishes hardware
observations, digital verification, subjective listening and open hypotheses.
The Lab is v0.13.3 and the experimental Master is V7.3 at the time of writing.
The verified listening reference is still V7.2. No vendor firmware, device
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

## Next experiment: V7.3 night soak (implementation ready, hardware result pending)

See [NIGHT_SOAK.md](../NIGHT_SOAK.md). Six independent 3600-second phases
(plus joins, verification and logging) compare 4/8192, 4/8192, 2/8192, 1/8192,
4/4096 and 4/8192 (input blocks/virtual renderer frames). Optional first
phase uses stereo rotation; remaining phases use the same eight-channel
diagnostic fixture or explicit local multichannel monitor. The reference
repeat checks whether performance changes over the night. With different
sources, compare only like-for-like phases.

The scheduler is opt-in via CLI; runs are visible in the Lab. The limit
is checked before joining and approximately every 15 seconds during guarded
runs; it is not an instantaneous hardware limiter. Actual PulseAudio
eight-channel graph and long-run hardware evidence are still pending
(the sandbox did not permit a local audio server). Six separate sessions
do not establish uninterrupted six-hour playback.

For a completed run inspect frame counts, peer hash checks, virtual starvation,
local clock diagnostics, source delivery, record-interval distributions,
receiver log coverage and any fresh XRUN/sync-lost evidence. If comparison
conditions differ, do not rank buffers solely by these metrics. Future work
includes a UI scheduler, clock adaptation/recovery, UMIK-1 acoustic measurement,
true 5.1.2 channel/bass management and Rust/Android integration.

## Related documentation

- [Current project status](../PROJECT_STATUS.md)
- [Roadmap](../ROADMAP.md)
- [Changelog](../CHANGELOG.md)
- [Master implementation and experimental notes](https://github.com/sin7ek/openwiim-lab/blob/experiment/master-v2/docs/MASTER_V2.md)
