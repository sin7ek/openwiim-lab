# OpenSurround Master V2.0 (experimental)

This branch adds an independently testable V2 runner on top of the **already
audible** A31 native stereo MP3 experiment. It does not replace the owner's
existing NUC PCM/MP3 worktrees, flash receivers, install a service or ship any
vendor firmware. It is not a WMRM 4.3 implementation.

## What is new

- Default 44.1 kHz stereo / 320 kbps; optional 48 kHz and 128 kbps reference.
- Bounded synthetic diagnostic input, 1–120 seconds. Four distinct channel-pair
  test patterns. The previous known-good 12-second test remains available.
- Guest accepted-input frame counts and monotonic elapsed nanoseconds logged
  while feeding the native encoder. Final count checked before declaring
  `SENDER PASS`. The timing residual uses the first accepted write as the
  reference. The final report is emitted *after* the final pacing sleep, so
  compare full stream duration with completion_residual_ms. The historical
  final_input_residual_ms includes the first-block offset; accepted-sample
  metrics exclude the final report. Existing reports can be compared without
  rerunning playback. This is **not** the WMRM wire PTS or receiver/acoustic latency.
- Selectable virtual-renderer clock: `legacy` (default, otherwise identical
  baseline calculation), or `precise` (nanosecond arithmetic with a carried
  sub-frame remainder). This is a controlled candidate improvement, not a
  demonstrated fix for 48 kHz receiver drift. Relative write pacing remains
  default; the older absolute pacing experiment remains independently selectable.
- Offline 8-channel S16LE → four stereo PCM pairs (no conversion or downmix).
  One live receiver per V2 process for now; **no simultaneous independent
  multi-receiver streams, shared hardware clock or acoustic synchronization
  has been established**. Do not start multiple native backends on the same
  address: the native service has fixed listener ports.
- Named, idle, standalone receiver preflight (status stop, or none with zero position and duration); no automatic volume API writes
  or firmware changes. The group advertises the receiver's current volume.
  Conservative default test ceiling 60%; choose a comfortable low listening
  level manually. Join is explicit; check group teardown in WiiM Home.
- Source firmware tree is mounted read-only and the existing exact SHA guard
  protects the temporary local encoder-reset overlay. The original guest
  library and existing master are never overwritten.
- Optional JSON report (new file only) and offline report comparison. No raw
  PCM, packet payload, device identity or firmware in the report.

## Install alongside the existing experiments

On the NUC, create a separate worktree from this branch:

```bash
cd ~/openwiim-lab
git fetch origin experiment/master-v2
git worktree add -b experiment/master-v2 ~/openwiim-master-v2 origin/experiment/master-v2
cd ~/openwiim-master-v2

python3 tools/master-v2.py plan
python3 tools/master-v2.py test --seconds 12
```

The second command is an **offline** source and signal preparation test. Add
`--run` explicitly for a hardware test. Native build requirements are the
same as the earlier A31 experiment: mipsel-linux-gnu-gcc, qemu-mipsel, bwrap,
timeout, cat, the owner's locally obtained compatible A31 rootfs (default
`~/openwiim-lab/evidence/firmware/arylic-rootfs`) and working bubblewrap setup.
Specify `--root` if it is elsewhere. Stop any previous experimental master
before running V2; leave the speaker standalone, stopped and unmuted.

## First physical test

Use an owned, spare receiver. Set receiver name/IP and let Linux identify
the source address on the route to that receiver:

```bash
RECEIVER=192.168.1.50  # replace with your actual test receiver
RECEIVER_NAME=TestSpeaker  # replace with your actual name
MASTER=$(ip -4 route get "$RECEIVER" | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1);exit}}')
mkdir -p ~/master-v2-results

python3 -u tools/master-v2.py test --run \
  --master "$MASTER" --receiver "$RECEIVER" --receiver-name "$RECEIVER_NAME" \
  --sample-rate 44100 --bitrate 320 --seconds 30 \
  --renderer legacy --tone-dbfs -18 \
  --report ~/master-v2-results/44100-legacy-30s.json
```

Use a manually selected comfortable volume and start with lower test level
(`--tone-dbfs -26`) if necessary. After each test, confirm that the receiver
left the test group; ungroup manually if needed. Do not change the selected
gain, pacing, duration or receiver between A/B comparisons.

1. Repeat the same command with `--renderer precise` and a fresh report filename.
2. Repeat legacy versus precise at 48000, matching all other settings.
3. Compare saved results:

```bash
python3 tools/master-v2.py compare ~/master-v2-results/*.json
```

The previous 12-second evidence favored 44.1 kHz. Extending to 30/60/120 s
is an experiment, not evidence that a continuous production master is ready.
Collect fresh receiver diagnostics and, if useful, a TCP 26001/clock capture
of these **synthetic tones only**. Guest stamp-glitch counts are local renderer
diagnostics, not acoustic glitches. Report "sender PASS" never asserts audible
output, correct wire timestamps, or receiver synchronization.

## Offline 5.1.2 routing

The input format/order is explicit: raw interleaved little-endian 16-bit
samples, no WAV header, at 44.1 or 48 kHz. Order:
`FL FR C LFE SL SR HL HR`. Other orderings must be converted explicitly.

```bash
python3 tools/master-v2.py route \
  --input /path/to/authorized-8ch-s16le.pcm \
  --sample-rate 48000 \
  --out-dir ~/master-v2-pairs
```

A new output directory receives front.pcm, center-sub.pcm, surround.pcm,
height.pcm and manifest.json. The manifest is emitted only after the split
finishes; never use partial files lacking a manifest. Pair files preserve every
sample byte exactly. They are **not** automatically delivered to devices by
this version. The live test command uses its own generated sine pattern for
the selected pair (`--pair front|center-sub|surround|height`).

## Validation and next gates

Pure-Python tests check routing, telemetry, source generation, private scope,
and both sample rates. Host GCC compiles every renderer/pacing combination
and exercises the exact integer clock core. The local development environment
does not have MIPS/QEMU, the private rootfs, or the user's speakers; cross-link
and hardware playback must be validated on the NUC.

Next:
1. Compare short/long sender and receiver diagnostics, including actual wire
   timing residuals, not just host input timing.
2. Establish two independently addressed native sessions with verified distinct
   identities / non-conflicting listeners. Do not reuse a single group as
   independent channel outputs.
3. Feed samples from a shared source timeline, establish receiver delay/drift
   and acoustic measurement. Only then enable simultaneous routing for 5.1.2.
4. Continue acquiring authorized newer ARM firmware in OpenLinkplay Lab;
   replacing the backend is separate from measuring this one.

## Physical input-clock comparison (2026-12-28)

Owner-supplied 30-second logs: precise renderer / 320 kbps at 44.1 kHz
relative pacing accepted all 1,323,000 frames, legacy final residual
954.742 ms, 24 local stamp-glitch diagnostics; 48 kHz accepted all 1,440,000
frames, final residual 1131.655 ms, 65 diagnostics.
Absolute pacing accepted the same counts with zero reported clock errors.
Periodic accepted sample residuals were 5.57–7.15 ms (44.1 kHz; first
telemetry line absent from JSON), and 0.85–5.04 ms (48 kHz).
Corrected full-duration completion residuals were 6.052 and 2.992 ms,
respectively. The original final residuals 29.272 and 24.325 ms include one
first-block reference offset because the final note occurs after pacing.
The local stamp-glitch count was 33 and 73. These figures support the
input-pacing improvement; neither receiver-side timing nor acoustic sync
was measured here. No transport/renderer behavior changed in the reporting
fix. Next capture matched synthetic TCP media and clock flows and receiver
diagnostics before deciding how to change the renderer or wire timing.
