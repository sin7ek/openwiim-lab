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
  No artificial default volume ceiling (100% API maximum); choose a comfortable
  low listening level manually. An explicit `--max-volume` remains optional. Join is explicit; check group teardown in WiiM Home.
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

## Matched absolute-pacing TCP capture (2026-12-28)

Owner supplied a private synthetic-tone capture (6,559 packets, 181.821 s).
The two SYN-anchored media directions reconstructed without byte gaps,
overlaps or backwards segment offsets. All 1,250 (48 kHz) and 1,148
(44.1 kHz) MP3 records advance media sequence by 1, sample-position
candidate by 1152, with encoded durations 30.000 and 29.989 seconds.
The 44.1 kHz final sub-frame tail is not a lost TCP record. No receiver
zero-window packets observed. 162/164 matched candidate clock exchanges
have median capture RTT 0.597/0.475 ms and first-to-last 10-exchange median
midpoint-estimated offset changes -1.847/-2.217 ms under a symmetric-path
assumption.

The **standalone 56-byte metadata** records (501/411; 488/403 distinct
nonzero time/sample pairs) independently show end residuals of
+1195.249/+280.509 ms. The candidate nanosecond clock advances nearly the
same duration as the capture (capture-minus-clock change -8.560/-1.137 ms);
the associated candidate sample counter advances less. The accumulated
residual increases in steps (58/15 steps >5 ms, maximum 75.502/27.014 ms)
rather than being explained by MP3 sequence loss or steadily drifting
clock RTT. These are candidate field semantics and not acoustic latency.
The owner reports audible drops; receiver syslog for these exact runs
was not supplied. No raw media, identifiers or captures are published.

New aggregate-only analyzer for classic Ethernet IPv4 PCAP, up to 64 MiB:
```bash
python3 tools/master-v2-wire.py ~/master-v2-results/master-v2-timing.pcap
```
Only the observed A31 56-byte header and stereo MP3 formats are handled;
other record types, missing SYN/gaps, conflicting overlaps and truncated
records are refused rather than guessed. Outputs include no addresses or
audio payloads. Clock estimates are not acoustic synchronization.

### Next controlled renderer experiment

Use the same 48 kHz/320 kbps/30 s/absolute/precise synthetic test settings,
volume and owned receiver as before. Add `--queue-probe` to **both** runs.
First use `--sink fifo` (original local PCM copy), then `--sink discard`
(skip only the unnecessary local PCM FIFO copy, retain the virtual clock
and all WMRM transport/encoder behavior). Capture both with the same
media/clock filter and run the offline analyzer. Do not start simultaneous
masters. Always use new report filenames and check ungrouping between runs.

The probe adds virtual queue demand/empty-event counters and max interval
between drain polls to periodic diagnostic write logs. Counter values
indicate *unserved virtual sample demand*, not observed physical receiver
underruns; startup/tail, QEMU scheduling and probe overhead can contribute.
The discard option is not a proven fix. Do not blindly rewrite timestamps
or infer sender/receiver sample-rate conversion. If residuals persist,
compare receiver logs and inspect the local renderer sample accounting
and timing generation, rather than altering the encoder.

Defaults retain the original renderer and FIFO; no change to the original
A31 overlay or receiver firmware. Host C compilation, source-generation
and synthetic PCAP tests pass; the new options still need physical NUC tests.

## Virtual queue A/B evidence and capacity experiment (2026-12-28)

Owner reports confirm the two 48 kHz/320 kbps/30 s/precise/absolute
sessions were discard first and FIFO second, despite both report filenames
containing "discard". The private synthetic-tone capture (6,833 packets)
contains 1,250 MP3 records in each session, no gaps/overlaps/backward
offsets and no zero-window packets. Aggregate values only:

| Measurement | Discard | FIFO |
| --- | ---: | ---: |
| Input completion residual (ms) | 5.601 | 4.507 |
| Unserved virtual frames at last periodic write | 42162 | 48866 |
| Unserved virtual demand (ms at 48000 Hz) | 878.375 | 1018.042 |
| Standalone candidate wire metadata residual (ms) | 881.379 | 1021.042 |
| Wire residual minus unserved demand (ms) | 3.004 | 3.001 |
| Maximum drain-call interval (ms) | 52.440 | 47.222 |
| Local stamp-glitch diagnostics | 58 | 61 |

This close agreement strongly supports the virtual renderer timing
hypothesis, but does not individually identify receiver audio drops or
prove causation. Both time-related metrics may share a clock source.
A 2048-frame capacity spans only 42.667 ms at 48 kHz even when full;
both measured maximum drain intervals exceed that duration.

The next isolated experiment exposes `--queue-frames 2048|4096|8192`
(default still 2048; larger capacities require precise). This only changes
the virtual queue capacity returned by its init callback, available
space and write backpressure. It does not change timestamps, encoder,
wire protocol, firmware on disk, or pacing. Larger capacities represent
85.333 or 170.667 ms at 48 kHz when full, may alter native buffering/latency
or callback behavior, and do not guarantee that the queue stays filled.

Hold the successful discard/precise/absolute/queue-probe settings and
other parameters fixed. Start with 4096, and only if needed compare
8192, using fresh report filenames and separately captured single
receiver sessions. Compare total virtual demand shortfall in milliseconds
and wire residuals, not filenames. If both remain high, investigate
callback scheduling and queue occupancy rather than inflating the buffer
further. Check receiver status/ungroup before each run. No raw capture
or receiver identity is included in this repository. No acoustic
verification for the A/B sessions; a low wire residual alone does not
prove receiver synchronization.

The `compare` command now exposes virtual queue capacity, estimated
unserved milliseconds and maximum poll milliseconds. The old reports
default to capacity 2048 and keep null values when queue telemetry is
absent. Unknown report filenames are reported as CLI errors.

## Short-run capacity milestone (2026-12-28)

Owner-supplied reports and separate private synthetic-tone captures confirm
the 4096 and 8192 capacity experiments at unchanged 48 kHz, 320 kbps,
30 s, precise/absolute, discard and queue-probe settings.

| Measurement | 2048 discard | 4096 discard | 8192 discard |
| --- | ---: | ---: | ---: |
| Accepted input samples (stereo frames) | 1440000 | 1440000 | 1440000 |
| Unserved virtual sample demand (frames) | 42162 | 3647 | 0 |
| Virtual empty events | 279 | 24 | 0 |
| Unserved virtual demand (ms) | 878.375 | 75.979 | 0 |
| Local stamp-glitch diagnostics | 58 | 5 | 0 |
| Input completion residual (ms) | 5.601 | 3.703 | 4.058 |
| Standalone candidate wire metadata residual (ms) | 881.379 | 76.257 | 0.009601 |
| Standalone candidate wire residual steps >5 ms | 42 | 4 | 0 |

All three sessions contain 1250 MP3 records with consecutive sequence
numbers and no missing TCP bytes or zero receiver window observations.
For 8192, over 469 standalone timing metadata pairs the residual range
is -0.015166 to +0.078012 ms, median +0.006701 ms. Across all timing
metadata the range is -0.075854 to +0.600559 ms, ending -0.051087 ms.
165 candidate clock exchanges have a median capture RTT of 0.490 ms
and estimated first-to-last offset change of +3.397 ms. No physical
output measurements or simultaneous independent masters in this test.

This result supports the virtual buffer timing hypothesis for this
particular owned-receiver workload. Prefer 8192/precise/absolute/discard
for the next controlled experiment, without changing defaults yet.
Actual queue occupancy, initial buffering latency, scheduling under
load, and cross-receiver/acoustic synchronization need separate
validation. Next gate: a 120-second single-receiver run at identical
settings, then repeated longer runs and other receivers. Do not equate
candidate wire timestamp residual to end-to-end delay or acoustic
synchronization. No private captures or receiver identities committed.

## 120-second capture and PCM experiment

The owner's separate 8192-frame capture contains 13,123 packets, 5,000
MP3 records and 1,878 standalone metadata records over 124.046 seconds.
The original wire analyzer's standalone candidate residual ends at
-0.014963 ms (range -0.029742 to +0.706819 ms), with zero positive
residual jumps >5 ms, zero TCP gaps/overlaps and no receiver zero-window
packets. Candidate clock exchanges: 602, median capture RTT 0.526 ms,
midpoint-estimated offset change +1.184299 ms. These are capture-only
results; no matching 120-second queue report or receiver acoustic
measurement is claimed here.

The new experimental `--codec pcm` selects the original native library
with the same exact SHA-256 guard. The temporary overlay contains a
byte-identical copy, not the MP3 reset suppression patch. The generated
guest configures the native original `pcm` codec and checks that the
encoder mode is 0 after writing. MP3 remains the default with its existing
mode 1 check and original temporary overlay. The PCM preparation test
works without firmware; physical MIPS/uClibc linking and receiver playback
require the user's NUC.

The separate legacy `--api-scheme http` is an explicit choice for older
local receivers on port 80. It uses getStatusEx and getPlayerStatus,
the same named/standalone/idle/volume checks, and the same explicit
join command. No automatic HTTP fallback or redirected/retried join.
HTTPS remains default for WiiM. Check ungrouping between tests. Use
synthetic tones and a comfortable volume.

First, reproduce the previous audible legacy Arylic PCM reference
at 44.1 kHz, keeping precise/absolute/discard/8192/probe settings.
Then run a 48 kHz reference and compare the modern Mini on HTTPS.
For example (set actual private receiver address and name locally):

```bash
python3 tools/master-v2.py test --run \
  --codec pcm --api-scheme http \
  --master "$MASTER" --receiver "$RECEIVER" --receiver-name "$RECEIVER_NAME" \
  --sample-rate 44100 --seconds 30 --renderer precise --pacing absolute \
  --sink discard --queue-probe --queue-frames 8192 --tone-dbfs -26 \
  --report ~/master-v2-results/pcm-reference-44100-$(date +%s).json
```

PCM has no MP3 bitrate option: 16-bit stereo at 44.1/48 kHz is
1411.2/1536 kbps before framing. Capture with the same TCP media/clock
filter, inspect `media_codec`, `codec_records`,
`candidate_codec_sample_frames`, `media_sample_steps`,
`media_sample_step_mismatches` and metadata residuals using
`master-v2-wire.py`. The analyzer now identifies observed stereo
format markers 0 (PCM) and 1 (MP3), accounts for PCM payload bytes/4,
supports same-rate mixed streams, and rejects malformed/unknown formats.
This is marker/length analysis with candidate S16 framing, not decoding
or a physical measurement. The previously observed 4152-byte PCM
records contain 4096 payload bytes (1024 stereo S16 sample frames).
Do not conflate wire format with receiver output.

The modern Mini previously reported internal PCM ALSA rates of
441000/480000, while sender headers contained the expected
44100/48000. No sample-rate/header manipulation or bypass is included.
The larger buffer should improve sender timing but may not fix that
receiver incompatibility. Compare receiver diagnostics and acoustic
output separately. Do not retry at higher volume if no audio is heard.

## 44.1 kHz PCM wire milestone (2026-12-29)

Physical 30-second reference receiver (legacy WMRM 4.2) and modern Mini
(WMRM 4.3.7) runs both report sender PASS with original PCM library,
precise/absolute/discard, 8192-frame queue, synthetic -26 dBFS diagnostic
pair. Both accepted 1323000 input stereo sample frames, reported zero
virtual unserved frames, zero empty events and zero sender stamp-glitch
diagnostics (last sampled write 2500). Input completion residuals
+3.721/+13.571 ms; maximum drain interval 8.024/8.441 ms.

Both private captures independently contain 1291 contiguous PCM records
with 1024 stereo S16 sample frames each, 1321984 transmitted frames
(5287936 bytes), 29.976961 s. Offline comparison against a freshly
generated identical diagnostic input confirms the entire reconstructed
PCM payload is a byte-identical prefix of the 30-second source for
both runs; no payload content or hashes exported. The final 1016
input sample frames are absent in both runs, consistent with unflushed
partial 1024-sample packet (not proven); no sequence gaps or sample-step
mismatches. Legacy capture zero overlap; Mini capture 2512 bytes of
byte-consistent TCP overlap, no gaps, no conflicting overlaps. Mini
cumulative TCP acknowledgement covers all reconstructed server media
stream bytes (and FIN sequence space). Acknowledgement does not prove
the receiver application rendered sound.

Standalone candidate timing metadata end residuals -0.014152/-0.020430
ms, max absolute residuals 0.304842/0.095897 ms, zero >5 ms positive
steps. Candidate clock exchanges 168/163, median capture RTT
0.4755/0.471 ms, estimated offset changes +0.171911/+3.077528 ms.
No zero receiver windows. Sender/wire results support bit-perfect
transport for the transmitted samples and stable timestamp generation;
receiver PCM rendering, actual playback rate, receiver cache/ALSA
underruns, acoustic output and inter-receiver alignment remain unverified.
Next obtain current authorized Mini diagnostics aligned to the test,
then verify 48 kHz and acoustic output separately before claiming
modern-device lossless playback. No private captures or IDs committed.


### Ultra join diagnosis

An owner Ultra PCM run passed both idle/volume checks and master initialization,
but the existing ConnectMasterAp:JoinGroupMaster request returned a response
other than plain `OK`. The sender aborted before any captured native clock/media
traffic. This is a control-plane failure, not a demonstrated PCM incompatibility.
Preserve the exact response (bounded to 512 characters) in the private sender
JSON and escaped sender log before aborting. Do not retry automatically, accept
unknown JSON replies, change the target's security settings or test audio on an
unverified group. Confirm the player is still standalone in WiiM Home. The next
owner test can use the same settings to collect the response; review it for
private content before sharing. No raw receiver response committed here.


A [WiiM forum thread](https://forum.wiimhome.com/threads/joingroupmaster-api-call-has-stopped-working.10809/)
reports the same result on Ultra firmware 5.2.836052 and successful native
Pro/Mini leader joins using `multiroom:JoinGroup:IP=<master>:uuid=<master UUID>`
(December 12, 2026). `--join-mode modern` is an explicit opt-in experiment using
that command and the existing own synthetic callback identity at node+36. The
default remains the old command, and no retry/fallback, third-party device UUID,
or relaxation of the idle/volume/ACK checks is introduced. Acceptance by an
Ultra when the leader is our synthetic master is unconfirmed: further native
discovery/identity or group negotiation may be required. The report records
join mode and bounded local response. This does not change codec or timing.


## Experimental PCM header markers: 4410 and 4800

Opt-in only: `--codec pcm --pcm-header divide10 --sample-rate 44100
--renderer precise --pacing absolute --queue-frames 8192 --queue-probe
--sink discard --seconds 120 --tone-dbfs -26`.
The previous mandatory 35% marker test limit is removed; set an optional
`--max-volume` if desired. Set a comfortable listening level before joining.
Use `--sample-rate 48000` for the 4800 marker; select 12/30 seconds for an
initial trial or up to 120 seconds for endurance testing.
Use the already verified join API for the selected standalone receiver.
Native mode is the default. The PCM library remains byte-identical.
The temporary executable exports wrappers for write, send, sendto, writev and
sendmsg, and matches only the nominated IPv4 TCP port-26001 connection. The
parser validates 56-byte metadata or the observed 4152-byte PCM framing,
replaces only the 44100 marker with 4410 or 48000 with 4800, selected at build
time from the actual input rate, and advances only on accepted bytes.
Unknown framing or unexpected peer aborts, and a final shim count is required.
No payload, timing, configuration or firmware change; no proxy or root access.
The explicit actual input rate remains 44100 or 48000: use `tools/master-v2-wire.py
--actual-rate 44100 CAPTURE.pcap` (or `--actual-rate 48000` for marker 4800) for offline analysis (requires the usual Lab
transport module available on PYTHONPATH). Confirm all captured marker values
and record counts, not just a successful sender exit. Host loopback and
owner-capture core tests passed. Owner MIPS builds and 4410 captures on Ultra
(12 s) and Pro (30 s) report correct 44.1 kHz renderer and no XRUN/sync-lost
lines. 4800 and 120-second hardware runs remain to be validated; no physical
audio output or acoustic sync was measured. If the experiment fails, check the exact
sender log, capture and manual group teardown before another run.

### MIPS cross compiler compatibility

Debian cross development headers are required for the optional shim
(`sudo apt install libc6-dev-mipsel-cross` on Debian 13). The target runtime
is still the firmware's uClibc. Resolve `getsockopt` from that libc instead
of allowing the cross glibc headers to produce a reference to
`__getsockopt64`. Only the integer SO_TYPE option is used. The host loopback
test deliberately redirects the header declaration to an unavailable symbol
to catch future accidental direct calls. This is a build compatibility fix,
not a new PCM format or verification of receiver output.

## Master V3 — one shared PCM timeline, multiple receivers (experimental)

The existing V2 branch now also includes `tools/master-v3.py` and a separate
multi-peer interposer. V2 stereo tests remain unchanged. V3 uses a single
native A31 WMRM 4.2 instance and its clock server. One eight-channel,
48 kHz S16LE diagnostic source is split into FL/FR, C/LFE, SL/SR and HL/HR.
The media socket shim validates native record framing, sequence, sample
position and carrier PCM before replacing only the payload for the chosen
peer (and optionally the 4800 marker). Each peer has an independent parser,
socket and lock. Playback is gated on all named receivers acknowledging
the join and reporting slave state. Exact sequence and record counts are
required for sender success. No original firmware bytes are modified.
The source is synthesized diagnostic tones, not music.

In the updated app, use **Audio tests → Master V3 · 5.1.2 channel routing**.
Start with two idle receivers, 16 s, sequential channel identification;
select modern or legacy join and native or divide10 header per receiver.
Role 13 here is logical height routing (HL/HR), not a new native WiiM role
command. The center-sub pair sends C on left and LFE on right; connect the
physical outputs appropriately. Up to four different peers may be selected,
including one pair alone. The sequential pattern is FL, FR, C, LFE, SL, SR,
HL, HR, one second per channel, then repeats. Unassigned pairs are silent
on the selected speakers. Duration 8–120 s in exact 8-second multiples;
48 kHz, -26 dBFS, 8192-frame virtual queue and absolute pacing.

For CLI-only testing, supply a local JSON file:
```json
{"master":"192.168.1.140","seconds":16,"pattern":"sequence","targets":[
  {"pair":"front","ip":"192.168.1.130","name":"Woonkamer","join_mode":"modern","scheme":"https","header":"divide10"},
  {"pair":"center-sub","ip":"192.168.1.131","name":"Center","join_mode":"modern","scheme":"https","header":"divide10"}
]}
```
```bash
python3 tools/master-v3.py plan --config targets.json
python3 -u tools/master-v3.py test --config targets.json --run --report result.json
```

The UI additionally captures each receiver's TCP stream, checks exact
PCM payload SHA-256 against its independently routed fixture, compares
record completion timing for common sample positions and collects optional
receiver logs. Capture timing is not acoustic timing. Offline routing and
framing tests pass; live multi-peer MIPS/QEMU behavior, output channels and
acoustic sync are not established until measured. If a join fails, manually
check groups before retrying. No volume set; the synthetic leader advertises
the minimum initial receiver volume. The existing V2 fixed-port lock is
shared so the two experiments cannot run together.

### V3.0.1 – continuous internal carrier and precise strict-failure diagnostics

First four-device hardware test: all modern joins/readbacks succeeded.
Each peer emitted 94 complete 1024-frame PCM records (96,256 frames),
and all four captured payloads exactly matched their generated prefixes.
The run aborted at 2.0053 seconds with a generic strict router error.
This is the first fully silent record of the previous front-pair carrier
(record 94); the actual rejected native bytes were not transmitted/captured,
so a silence optimization or alternate native framing is a hypothesis.
V3.0.1 uses the proven continuous V2 diagnostic carrier independently of
the four routed pair fixtures. Actual routed tones and silence stay identical.
The parser still rejects altered carrier bytes, unexpected record types,
invalid sequence/sample positions or bounds; logs identify which check failed.
The hardware run is still required. Common metadata timestamps matched
across peers, but network timing is not acoustic synchronization.

## V4 follow-up
Playback state is observational during explicit local joins; group flag, named
identity, volume and known existing followers are checked. Standalone playback
can be replaced. See [Master V4](MASTER_V4.md) for bounded live/file input.

### V4.1 channel matrix

`tools/master-v4.py` accepts an optional `matrix` object in its config. Without it
the original reference mapping remains unchanged. Each of the four existing pair
keys must have two eight-element rows in FL FR C LFE SL SR HL HR order. Coefficients
are finite linear amplitudes in [-1,1]. Gain and delay are applied per input (with
input saturation), then the rows are summed, rounded and saturated to signed 16-bit.
The host report contains row labels, coefficients, input and output peak/clipping
counts and conservative full-scale sum bounds. No receiver role or timing protocol
changes.

Example home theater preset:

```json
{
  "front": [[0.5,0,0,0.5,0,0,0,0], [0,0.5,0,0.5,0,0,0,0]],
  "center-sub": [[0,0,1,0,0,0,0,0], [0,0,1,0,0,0,0,0]],
  "surround": [[0,0,0,0,1,0,0,0], [0,0,0,0,0,1,0,0]],
  "height": [[0,0,0,0,0,0,1,0], [0,0,0,0,0,0,0,1]]
}
```

This blends LFE with both front outputs (6.02 dB attenuation on each contributing
signal for sum headroom at unity gains), and presents mono C on both Center outputs.
This is stereo LFE mixing, not a discrete subwoofer channel or bass management.
Apply additional channel gain/delay or a custom row only after checking headroom.
No resampling or automatic speaker crossover is added. Dense matrices may increase
CPU usage on the NUC; check queue and capture diagnostics before long live runs.

## V5.0 experimental continuous diagnostic soak

`tools/master-v5.py plan --config CONFIG.json --report PLAN.json` validates
8–3600 s durations in multiples of eight using the V4.1 matrix and gain.
`test --run --config CONFIG.json --report RESULT.json` performs a single
native master session on owned local receivers using the existing firmware
root and join barrier. Select V5 in Lab 0.11+. Only generated test input and
zero delays are allowed, because the exact eight-second fixture repeats.
The native assembly wraps its carrier pointer at the fixture end, but its
remaining-byte count, absolute pacer and sample positions advance for the
entire logical duration. Router bounds check the full logical duration,
then index the period. Per-route expected SHA-256 covers the entire logical
payload. The guest fixture allocation is about 1.54 MB per carrier/pair
rather than 691.2 MB per pair for one hour. V3/V4 retain existing limits.
Host C and synthetic PCAP tests are not hardware validation: run 120 s
with V5 before trying 3600 s. No permanent external streaming, acoustic
sync, or reconnect/automatic recovery is promised by this milestone.

## V6.0 experimental bounded live PCM

V6 retains V5's native timeline and 8-second carrier, but never repeats the
actual payload by assumption. A host producer accepts eight-channel 48 kHz
S16LE (FL FR C LFE SL SR HL HR) from a local raw file, WAV/FLAC, named FIFO or
CLI stdin. The documented matrix, gain and delay are applied block-by-block.
An eight-second circular file per stereo pair is populated before a common
sparse-size ready watermark advances. Each guest ACK advances only after a
complete native PCM record is accepted by TCP. The slowest peer bounds
producer progress, and a short underrun fails closed instead of replaying
stale data or inventing silence. The firmware and ring are read-only to the
guest; only private ACK files can be written. The host checks complete input,
per-peer final ACK and SHA-256; Lab independently hashes the capture.

Select V6 in Lab 0.12.0. First run 120 s generated diagnostic with the
previously verified modern join/header/matrix, then test a genuine live FIFO.
Use the local audio-inputs directory displayed by Lab:

```bash
mkdir -p ~/openwiim-lab/data/audio-inputs
mkfifo -m 600 ~/openwiim-lab/data/audio-inputs/v6-live.pcm
cd ~/openwiim-master-v2
python3 tools/master-v6-feed.py --fifo ~/openwiim-lab/data/audio-inputs/v6-live.pcm --seconds 120
```

The writer waits up to 180 seconds for V6 to open the FIFO. In Lab choose
Live PCM FIFO, filename v6-live.pcm, 120 s, same four peers and known working
routing. The fixture changes amplitude per cycle and is paced from a
separate process; it exercises net-new source frames and ring wraps. It is
not an HDMI capture or actual film. For real multichannel capture validate
the input order, sample rate and source clock first. Stop the writer after
a failed test. Use the compact summary ZIP. V5 remains the proven
diagnostic baseline. The 8192-frame native virtual queue is unchanged;
the 8-second ring is a capacity, not a mandated eight-second playback
latency. Current startup prebuffer is at least 32768 input frames.
A source clock different from the WMRM clock may eventually cause
backpressure or shortage. No ASRC, continuous recovery, indefinite
session, or acoustic synchronization is provided. Host tests do not
validate MIPS guest ABI or real receiver playback.

### V7.0 — live latency pilot (experimental, bounded)

V6's two-minute external FIFO run passed full payload verification on four
receivers and had no logged receiver underruns or virtual sender starvation.
V7 deliberately preserves the same PCM carrier, native clock, routing matrix,
8192-frame native virtual queue and 8-second bounded ring.

- Choose 8/16/32/64 blocks of 1024 frames as the input prebuffer (171/341/683/1365
  ms nominal). These are input lead targets, **not** end-to-end delay. Start with
  32 for comparison, then 16 and 8. Check all hashes, virtual queue, source and
  receiver diagnostics. Revert to 32 or 64 if starvation occurs.
- Live backends: external FIFO (unchanged); independent automatically paced
  diagnostic subprocess; explicit ALSA PCM (arecord, fatal XRUN); explicit
  PipeWire target (pw-cat). The last two must provide/route 8-channel S16LE
  PCM at 48 kHz in FL FR C LFE SL SR HL HR order. PipeWire requests the
  FL FR FC LFE SL SR TFL TFR map; an audio graph may remix/resample; verify
  the actual channel mapping and level. No implicit default capture device.
- Host timing report: complete-block read rate, residuals, max read gap,
  min fastest/slowest accepted-TCP lead and sampled series. Timing includes
  buffering, producer backpressure and scheduling, not oscillator drift or DAC
  timing. A zero lead is not necessarily a receiver underrun.
- All runs still have a fixed 8–3600 s duration. Explicit stop or source/peer
  failure is fail-closed, not a seamless reconnection or silent sample fill.
  No ASRC, automatic clock servo, physical capture latency, indefinite
  rollover or hybrid receiver backend is enabled.
- Do not use the test tones at high volume. Physical speaker sync requires
  a separate acoustic measurement.

In the Lab 0.13+ UI use V7, Live PCM, Automatic paced diagnostic, duration
120s, 32 blocks, then 16 and 8. No terminal writer needed. For a CLI plan:
set `source: live`, `live_backend: fixture`, `prebuffer_blocks: 32` in the
normal multichannel JSON and run `python3 tools/master-v7.py plan --config config.json`.
For external FIFO use `live_backend: fifo` and `--input /path/to/fifo`.
For hardware input select `alsa` or `pipewire` and set `capture_target`;
the child only starts after verified group setup and shuts down with the run.


### V7.1 — independent buffer sweep

Owner-provided 120 s diagnostic runs with four modern WiiM receivers at
48 kHz all passed complete per-peer PCM hashes at 32, 16 and 8 input
blocks. Each used the same 8192-frame native virtual renderer queue.
The 8-block run accepted 5,760,000 frames per pair, had zero sampled
virtual unserved frames, zero sender stamp glitches and matching-time
receiver logs without underrun/XRUN/sync-lost lines. Sampled common
candidate timestamp deltas were zero; acoustic output remains unmeasured.

V7.1 adds 4, 2 and 1 input blocks (85.3, 42.7 and 21.3 ms nominal);
the 1024-frame block size, native 48 kHz PCM protocol and ring capacity
remain unchanged. The separate `native_queue_frames` config setting
selects 8192 (default), 4096 or 2048 frames. This controls the local
virtual renderer, **not** a receiver's physical buffer. The original
defaults remain unchanged for older engines and V7 configurations.
In Lab 0.13.1 update Master as well; the extra choices appear only
with the latency-sweep capability.

Change one setting at a time: test 4 blocks with 8192 queue for 120 s,
then 2 and 1 if successful. Confirm the full wire hashes, no queue
starvation, no sender clock glitches, and matching receiver logs;
a sender PASS alone is insufficient. Re-run the shortest passing
setting at 600 or 3600 s before reducing the virtual queue, starting
at 4096 while keeping input lead fixed. Set the previous passing
buffers again after a failure. No new automatic adaptation, ASRC,
receiver buffer control, loss concealment or reconnect is implemented.
The two capacities cannot be added to infer end-to-end delay.
Smaller buffers are experimental even if offline tests pass.


### V7.2 — listening rotation

Optional config `rotation_mode: "pairs" | "channels"` and
`rotation_seconds: 1 | 2 | 4 | 8` (default 2) for `source: "media"`
(local WAV/FLAC) or `source: "live"` (stereo FIFO, ALSA, PipeWire, or
`live_backend: "pulse-monitor"` with an explicit local `.monitor` target).
Requires at least two selected slots. Media rotation decodes/resamples
to stereo 48 kHz signed 16-bit little-endian and is paced on an absolute
host monotonic timeline. Live inputs use source delivery. Mono is the
average of stereo L/R. Rotate only among selected pairs in canonical
FL/FR, C, SL/SR, HL/HR order, or each of FL FR C SL SR HL HR separately.
A slot is switched at an exact sample index even inside a 1024-frame block.
The source is continuous; inactive logical channels carry zeros, no
LFE test or silence fill for data loss. Fixed −18 dB source trim precedes
the existing matrix and gains/delays. Without explicit matrix a rotation
uses unity fronts and dual-mono center; custom matrices still apply.
Rotation off preserves the previous eight-channel paths.
No fade, source loop, automatic rejoin or new protocol/codec.

The rotation report contains decoded stereo SHA-256, frame count, slot
order and number of handoffs, source trim and media format, plus existing
delivery, ring, per-receiver payload digests, captured wire and log
evidence. A synthetic FLAC ring test verifies exact independently
calculated output samples; neither receiver timing nor audible
handoff smoothness is established offline.


### V7.2 live stereo listening rotation — verified milestone (2026-12-29)

Two owner-operated 120-second sessions using live local player PCM via an
explicit PulseAudio monitor completed on four modern WiiM receivers.
Both used 48 kHz stereo S16LE, wire marker 4800, the unity-front/mono-center
listening matrix, zero channel gains/delays, -18 dB source trim, 2 s
receiver-pair slots, 4 input blocks (4096 frames) and an 8192-frame
virtual renderer queue. Each session transmitted 5,760,000 frames per
receiver, with all four full wire payload hashes matching and 59
sample-domain handoffs, no clipping, no ring backpressure, no sampled
virtual unserved frames or sender stamp glitches. Sampled common candidate
metadata timestamp deltas were zero for all six receiver comparisons.
Available receiver log sessions around the runs reported 48 kHz format
and no underrun, XRUN or sync-lost lines. A final cache-empty line occurred
at normal session closure.

The second successful session used 35% initial receiver volume; the
owner explicitly confirmed continuous audible playback across the
different speakers with no perceived gaps. Max accepted-sample residual
was 4.504 ms, max host read completion gap 59.740 ms and worst observed
record availability interval 69.563 ms. These are host/wire metrics,
not an acoustic delay measurement. This is a subjective listening pass,
not measured sample-aligned DAC output or lip-sync.

The initial monitor-open error was fixed by setting the Lab system
service's PULSE_SERVER to the same user's existing local PulseAudio
Unix socket. No change to PCM, matrix or buffer sizes was necessary.
Preserve the 4-block/8192-frame configuration as the live-radio baseline.
The next individual-channel result is recorded below. Longer live soak,
shorter input lead, acoustic calibration and mixed receiver transport remain
open.
No private device identities, audio, packet captures or raw logs committed.

## V7.3: overnight sweep support

V7.3 retains the V7.2 stereo rotation and adds a distinct pulse-multichannel backend: explicit monitor, eight channels, exact FL,FR,C,LFE,SL,SR,aux0,aux1 channel map and no remix. pactl validates the source layout before any join. The paced diagnostic fixture can also generate simultaneous channel tones. An optional max_volume config checks the receiver volume before joining; the Lab can additionally watch volume during the session. No new transport, native Dolby role, or acoustic synchronization claims. The six-run scheduler is on main (openwiim_lab.night_soak); each phase remains bounded to 3600 seconds.

### V7.2 individual channels — follow-up evidence (2026-12-29)

A later owner summary verified a 120-second, 48 kHz four-receiver session
at the same 4-block/8192-frame reference with one-second individual-channel
handoffs. All 5,760,000 frames per receiver matched exact wire payload
hashes (23,040,000 PCM bytes each), 119 handoffs, zero clipping, ring
backpressure, virtual unserved frames or sender stamp glitches. Six
sampled common candidate timestamp comparisons were 0 ms. Center was
left-only. Sender max accepted-sample residual 6.272 ms, max host read
completion gap 59.966 ms, worst record-availability interval 337.118 ms
on the surround pair. Matching-time log sessions reported no
underrun/XRUN/sync-lost lines; final cache-empty at closure. The outlier
does not by itself establish an audible gap. Earlier pair rotation was
subjectively confirmed gapless, but individual-channel acoustics were
not independently measured.

The V7.3 implementation is tested offline (46 Master tests passed), not
on the physical multi-source Pulse graph or overnight run. See the
[consolidated findings](https://github.com/sin7ek/openwiim-lab/blob/main/docs/PCM_RESEARCH_RESULTS.md)
and [night soak instructions](https://github.com/sin7ek/openwiim-lab/blob/main/NIGHT_SOAK.md).


### Experimental 1024-frame virtual renderer

V7 now accepts `native_queue_frames=1024` (21.33 ms at 48 kHz), in addition
to 2048/4096/8192, with the precise virtual renderer. It passes the selected
capacity through to the native build and retains queue instrumentation.
The capability is advertised separately to updated Lab clients. No receiver
buffer, DAC latency or WMRM firmware change is implied. Smaller queues may
starve under scheduling jitter: qualify with a short real-hardware test
before any long run. The previously measured six-hour 4/8192, 2/8192,
1/8192 and 4/4096 configurations are the reference; this combined and 1024
frame sweep is not yet hardware-validated.
