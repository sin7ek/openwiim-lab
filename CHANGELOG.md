# Changelog

## 0.13.5 — Split low-latency soak (experimental)

- Two independent profiles: four-hour combined buffer sweep, then two-hour reference/candidate comparison, with 120-second qualification runs, bounded retries and optional same-day finish time.
- V7 adds experimental 1024-frame virtual renderer (requires updated Master); existing defaults unchanged.
- Sampled queue extrema and per-peer/minute record availability in summaries. Log collector distinguishes unavailable identity from positively changed identity; timestamp/duration-based session association does not establish acoustic sync.
- Owner six-hour fixture soak: all 24 stereo streams verified, zero virtual starvation, three local stamp-glitch lines. New buffer combinations not yet hardware-validated.

## 0.13.4 — Night soak retries (experimental)

- Two automatic retries per terminal failed phase, then continue with the next phase after safety preflight. Configurable 0–2 retries.
- Preserve every attempt and phase outcome, with a disk-space reserve for remaining first attempts. Manual cancellation, volume safety alarms, unsafe topology and uncertain run state abort the sweep. Completed noisy/underrun measurements are not retried.
- Retry orchestration and safety decisions covered by mocked API tests; full overnight hardware run still pending.

## 0.13.3 — Night soak (experimental)

- Local opt-in six-phase overnight buffer sweep, each run retaining its own full PCM wire verification, syslogs and compact summary.
- Explicit low-volume limit at join and sampled guard during a run; never raises volume or changes saved groups.
- Eight-channel Pulse monitor input with exact channel map; independent local players can feed different pairs. See [Night soak](NIGHT_SOAK.md). Hardware validation of this input and the complete overnight sweep remains pending.

## 0.13.2 — Listening rotation (experimental)

- V7.2 routes continuous local WAV/FLAC or live stereo PCM between selected pairs or individual channels at sample-exact 1/2/4/8 s intervals. All peers stay joined and receive continuous PCM (silence when inactive); no repeat/restart at handoff.
- Local player/radio capture through an explicit PulseAudio/PipeWire-Pulse monitor (parec), or ALSA/PipeWire/FIFO; no network media fetch by the Lab. File rotation resamples/downmixes to stereo 48 kHz. Source trim is −18 dB before configurable gain/delay/matrix.
- New unity-front/mono-center listening preset and rotation telemetry in the compact evidence. LFE is not independently exercised. Existing native eight-channel modes unchanged.
- Synthetic FLAC decode and real ring verification passed offline. Subsequent owner hardware results: 120 s pair and individual-channel rotation, all four PCM payloads exact, zero virtual starvation/glitches, 119 handoffs in the individual run. Pair-rotation listening explicitly reported gapless; physical synchronization remains unmeasured. See [research findings](docs/PCM_RESEARCH_RESULTS.md).

## 0.13.1 — Independent latency sweep (experimental)

- V7.1 adds 1/2/4 input blocks and a separate 2048/4096/8192-frame virtual renderer queue. Requires the updated Master checkout; old V7.0 remains usable with its original limits and default queue.
- Show sampled queue minimum, unserved duration, and sender stamp glitches alongside input prebuffer and wire evidence. Neither buffer is a physical receiver latency setting.
- The 32/16/8-block four-peer 120 s tests passed full PCM verification with no logged underrun or virtual starvation. Smaller settings require hardware validation.

## 0.13.0 — Live latency pilot (experimental)

- V7: adjustable input prebuffer, independent automatic realtime fixture, explicit ALSA/PipeWire capture, FIFO, input delivery/peer lead telemetry. Existing V6 engine and 48 kHz PCM transport preserved.
- V7 uses per-peer PCAP verification, compact ZIP and syslog collection; no automatic reconnect, drift correction or indefinite session yet. Hardware capture/shorter prebuffer require local validation.
- Offline LC3plus HR benchmark tests 2.5/5/10 ms at 160 kbit/s/channel; does not change WiiM transport or prove Rust node interop.

## 0.12.0 — Bounded live PCM (experimental)

- V6 engine: local raw/WAV/FLAC/FIFO or diagnostic source, up to 60 minutes, gain, delay and matrix.
- Streaming capture verification and compact ZIP for V6, ring capacity, backpressure and complete-record ACK metrics.
- V3–V5 remain selectable; offline tests only for V6. Mixed Android/WiiM receivers and acoustic calibration are future work.

## 0.11.0 — Bounded V5 soak and compact diagnostics

- Experimental V5 generated PCM tests from 8 to 3600 s: one continuous native session, repeated 8 s fixture, 48 kHz, explicit matrix and zero delay. V4.1 remains available for external inputs.
- Streaming classic PCAP verification hashes every PCM payload and checks all sequences, with bounded TCP reorder history. Sampled cross-peer timing, per-minute packet-availability intervals and minute read-only status samples.
- Compact summary ZIP for all new runs; V5 retains captures and logs as individual local files, not a second giant full archive. Includes private local names/IPs.
- No hardware soak, physical playback/sync or permanent input service verified by offline tests.

## 0.10.1 — Master V4.1 matrix and receiver diagnostics

- Per-stereo-output 8-input matrix with reference, home-theater and custom presets. Default UI preset routes LFE into both front channels at 0.5 and center to both center outputs; original CLI default remains reference. Gain/delay precede the mix.
- Conservative peak bound and per-output clipping/peak evidence. Diagnostic PCAPs independently checked against expected sparse PCM samples across one full eight-second cycle, in addition to full-stream hashes.
- Post-test syslogs: one refresh, verified-device retries with 5/10/20-second waits, archive integrity check and attempt history. Multi-receiver downloads run concurrently.
- Fetch later logs from a finished run without playback, up to three requests per receiver; store distinct files and update the evidence ZIP. Historical run UUIDs may be missing; compare the original recorded name/IP/scheme and the registered UUID.
- Physical subwoofer routing, output latency and acoustic synchronization remain unverified.

## 0.10.0 — Master V4 input and channel DSP

- V4 diagnostic, raw PCM, local WAV/FLAC and live FIFO modes (bounded 8–120 s).
- Per-channel gain and delay, complete source and PCAP SHA-256 evidence.
- Standalone playback status no longer blocks explicit grouping in updated Master.
- Existing groups are not automatically dissolved; external input may be full scale.
- V4 transport changes require hardware verification; acoustic sync remains unverified.

## 0.9.0 — experimental shared-clock multichannel PCM

- Master V3 panel: four independently assigned FL/FR, C/LFE, SL/SR and HL/HR (logical role 13) pairs.
- 48 kHz, -26 dBFS, 8–120 s in 8-second multiples, sequential channel identification or continuous tones; independent legacy/modern join and PCM marker per receiver.
- One capture per receiver, exact expected PCM payload SHA-256 verification and common-sample TCP capture timing, optional per-receiver logs. No native home-theater role writes; acoustic timing remains unverified.


## 0.8.5 — 2026-12-29

- Add actual local volume sliders and mute with readback on Devices, Audio tests and Group explorer, including individual follower controls through the verified leader.
- Add ordinary multiroom join (Modern/Legacy), member removal and ungroup with explicit confirmation and membership readback. Existing theatre/profile operations remain separate.
- Remove the artificial 35%/60% test volume ceilings by default; optional CLI ceiling stays supported. Update Master V2 first. No automatic volume adjustment during tests.
- Owner Mini (Buiten): Modern join, 30 s 44.1 kHz PCM with 4410 marker, matching reported renderer and verified wire framing; no XRUN/sync-lost lines. Acoustic output not measured.

## 0.8.4 — 2026-12-29

- Extend the opt-in PCM header-only experiment to actual 44.1/48 kHz, corresponding markers 4410/4800, and durations through 120 seconds. Requires updated Master V2 for 48 kHz or runs longer than 30 seconds; safeguards and capture verification retained.
- Report volume-limit failures and whether the join was attempted directly in the results UI. No automatic volume adjustment.
- Owner captures show 44.1 kHz marker verification, correct 44.1 kHz receiver renderer and no XRUN/sync-lost lines on Ultra (12 s, Modern join) and Pro (30 s, Legacy join). Physical playback and 48 kHz/120 s await verification.

## 0.8.3 — 2026-12-29

- Add opt-in 4410 Hz PCM wire-marker experiment with actual 44.1 kHz input, bounded playback, capture required and no device firmware changes. Update Master V2 separately first.
- Distinguish declared header rate from actual input rate; validate all captured PCM and metadata record counts against the temporary sender shim and preserve true input-rate timing.
- Report receiver rates relative to actual input and explicitly distinguish wire verification from acoustic playback. Native PCM and MP3 remain unchanged.

## 0.8.2 — 2026-12-29

- Add separate confirmed Master V2 updates from the fixed experiment/master-v2 branch using the configured checkout; no Lab restart. Same authenticated non-root and clean fast-forward safeguards.
- Correct receiver session analysis for an ALSA reinitialization after the first packet; recognize ex2 DMix lines and count XRUN and sync-lost diagnostics separately.
- Owner Ultra capture validates Modern join and PCM transport, not gap-free audio: log reports 441000 Hz format, 192000 Hz renderer and repeated XRUNs.

## 0.8.1 — 2026-12-29

- Add explicit Modern group join mode to Audio tests, delegating to the updated Master V2 checkout. Legacy remains default; no retry or fallback.
- Show join API and acknowledgement separately from streaming success. The Ultra 5.2.836052 native-device join workaround is documented by the WiiM community; synthetic lab master compatibility remains unverified.

## 0.8.0 — 2026-12-29

- Add authenticated, opt-in System & updates page: inspect current revision, explicitly check official main, apply clean code-only fast-forwards and request a supervised restart; verify the new process before reloading.
- Refuse updates during audio tests, unconfirmed revisions, divergent or modified worktrees, mismatched origins and changed dependency files. No root commands or arbitrary refs.
- Add in-browser literal search and bounded text views for decoded receiver logs, per-run sender/capture/receiver logs and private rotating Lab service logs.
- Document the next PCM header-only rate experiment: observed 44,100 Hz field vs candidate 4,410 marker, unchanged actual PCM and clock. No live header substitution yet.

## 0.7.0 — 2026-12-29

- Add opt-in non-root Master V2 Audio tests UI, typed presets, cancellation, automatic filtered dumpcap acquisition, before/after receiver archive fingerprints, local report analysis and per-run private ZIP bundles.
- Decode Pro-style application.log archives as well as Mini sys.log, reuse the existing 10240-byte mask format from openwiim-syslog-decode-v2.py, and report timestamp ranges and stale archives.
- Associate a unique log session with captured media start/rate where possible. Experimental getSyslog-style local refresh request still requires hardware validation. No automatic ungroup or volume adjustment.

## 0.6.0 — 2026-12-29

- Add Diagnostics workspace: registered-device syslog download, bounded local decoding and per-session WMRM renderer rates, underrun and cache counters. No device log or decode mask is distributed.
- Add read-only Master V2 TCP PCM/MP3 capture analysis and JSON run comparison; export aggregate reports only.
- Validated the parser against the owner-provided Mini PCM diagnostic; physical UI download and other hardware log formats remain to be tested.

## 0.5.1 — 2026-12-28

- Add offline PCAP OTA hostname discovery (DNS and TLS SNI), bounded input and redacted JSON export. No URL reconstruction, decryption or network requests.

## 0.5.0 — 2026-12-28

- Add preview/confirm deletion of inactive lab-named 5.1.2 role-13 profiles, full-list backup, stale-state refusal, one write and exact readback. Hardware verification remains open.
- Add redacted hardware, release, WMRM and OTA capability comparison for registered players.

## Unreleased — native control trace and research (2026-12-27)

- Add experimental group audio delay (`leadtime`) catalog read and optional pywiim CLI, including scalar/object response normalization and explicitly confirmed compare-before-write/readback. Actual setter behavior and delay units/range remain unverified; no web write enabled.

- Add independent, opt-in IPv4 SSDP discovery experiment for the own-identity read-only HTTP probe, restricted to one client with bounded runtime and responses. Android discovery traffic includes SSDP and mDNS; visibility is still unverified. Sixteen focused identity tests pass.

- Owner screenshot confirms OpenSurround-Lab listed in Windows WiiM Home after read-only GetControlDeviceInfo discovery implementation. No selection, grouping, playback or Android visibility verified.

- Windows client observed requesting GetControlDeviceInfo. Add opt-in minimal RenderingControl service description and strictly validated read-only SOAP getter returning synthetic standalone status and empty group membership under the lab identity. No eventing or device-changing actions, no copied reference identifiers. Eleven focused tests pass; app acceptance pending.

- Add optional explicit extra clients or bounded local private /24-or-narrower discovery authorization; log recognized UPnP SOAP service/action identifiers without processing bodies or executing actions. No changes to playback support. Ten focused tests pass.

- Normalize bounded origin-form description requests and unique allowlisted read-only status commands with extra query fields. Diagnostic hints show only simple read-command names to authorized app probe peer; duplicate commands and writes remain rejected. Eight focused tests pass. App visibility not verified.

- Add bounded method and path-only discovery hints for the explicitly authorized app-probe peer. Omit query values and redact numeric or suspicious segments; no extra endpoints or access permissions. Seven focused tests pass.

- Fix discovery logging on unparsed/idle connections, bound concurrent requests, and classify probable TLS on the plain HTTP port without logging raw traffic. Authorized peer restriction and read-only routes unchanged; six focused tests pass. App visibility not verified.

- Record three valid synthetic loopback clock exchanges with native WMRM and clean shutdown. Extend temporary own-identity mDNS probe with opt-in three static read-only status responses to an authorized phone; no command or media support. Five focused identity tests pass.

- Verify native WMRM isolated listeners with a five-second hold and private runtime directory: TCP 24012/25012, UDP 27002, local IPC, clean exit. No media or external receiver tested.

- Record owner-verified isolated NUC MIPS emulation, direct WMRM 4.2 version call and native master init/deinit exit 0. TCP clock startup logged, local IPC bind failed. No receiver traffic or independent identity validation.

- Document owner-supplied legacy A31 firmware inspection: two CRC-consistent rootfs images, native WMRM components and static TCP command send/receive references to Triple DES ECB wrappers. No captured-record decryption, firmware redistribution, live changes or current WiiM cipher verification.

- Add opt-in independent directional marker mode to handshake_trace and redacted first-candidate comparisons across unequal lengths and same-capture sessions. Document measured Arylic/Mini interoperability and 432-byte master candidate. No cipher or native sender identified.

- Add bounded offline DEX cross-reference CLI with instruction-boundary parsing, group/crypto/HTTP/JNI and fixed port-constant indicators, three-edge reference paths, and synthetic tests. APK research verifies group manager HTTP path; no WMRM cipher or sender identified.

- Add offline protocol_analyzer CLI: deduplicated width/phase sweep, entropy and cross-slot recurrence, plus optional bounded DEX/ELF indicator inventory of private APK/XAPK. Seven new synthetic tests; no key search, live network traffic or cipher identification.

- Extend offline handshake matrix with per-changed-block bit distances and total differences; document controlled name diffusion and proposed same-model contrast. No cipher or native sender identified.

- Add an optional offline TCP 25012 control trace CLI with SYN-aware session separation, bounded reassembly, overlap/gap reporting and redacted first-window comparisons. No live sender or web-service change.
- Add optional isolated metadata-only identity_advertise probe with own UDN, HTTP description, and opt-in temporary Avahi publication; not a media renderer or native sender.
- Add offline handshake_matrix CLI for cross-session exact equivalence classes and ordinal candidate record comparisons, with redacted output and synthetic tests.
- Add offline handshake_trace CLI for candidate eight-byte marker recurrence and same-length record comparisons in reassembled control streams; no raw payload output or live sender.
- Reanalyze seven private captures: confirm the stereo Pro/Ultra differential and isolate an additional single differing eight-byte block at offset 304 in three same-master theater sessions.

- Record repeatable, audibly confirmed native MP3 playback (tone and local-file stereo) via a private isolated software-master experiment.
- Document Join API and SearchGroup no-replay controls, first-record master identity registration, and the differential Pro/Ultra control analysis.
- Distinguish the stereo TCP MP3 proof from the earlier LC3plus HR/UDP offline codec evidence; keep independent identity, multi-receiver playback, lossless and sync open.
- Update research roadmap and status; static APK findings are hypotheses for WMRM, not identified encryption. No live sender, API or release-version change.

## 0.4.4 — 2026-12-26

- Analyze WMRM SearchGroup announcements, selected TCP connections, candidate clock exchanges and relative audio-stream windows.
- Exclude same-receiver or temporally unrelated sequence/tick comparisons; redact identities and payloads in exports.
- Document physical evidence for separate discovery, timing, opaque control and media transport.

## 0.4.3 — 2026-12-26

- Add separately opted-in creation of a new saved role-13 profile from a fresh dry run, with unique name/ID, identity and stale-list checks.
- Persist private pre-write backup, send one fixed raw POST, verify existing profiles/current ID and appended profile through readback. No activation, deletion, overwrite or automatic retry.
- Add profile creation controls and downloadable result; clarify experimental topology versus audio support.

## 0.4.2 — 2026-12-26

- Fix saved-profile activation during an in-flight topology read: stop monitoring, wait for the pending read, prevent stale rendering and duplicate activation.
- Add separate `OPENWIIM_HEIGHT_CONTROL=1` opt-in alongside group control for existing type-3 profiles containing role 13. Retain strict identity and topology readback; no new profile writes or other height roles.
- Clearly mark experimental height activation; independent height audio remains unverified.

## 0.4.1 — 2026-12-26

- Add read-only Firmware Explorer with redacted JSON downloads and multi-device comparison.
- Add offline PCAP Transport Analyzer for observed port 26002 framing, stream comparison, timing and anonymized export.
- Document physical surround/height duplication and byte-equal candidate data bodies; no independent height or Atmos support claimed.

## 0.4.0 — 2026-12-26

- Add separate 5.1.2 research tab, fixed read-only capability probes, JSON downloads and offline role-13 profile preview with untouched source backup. No experimental write controls.
- Trace Ultimate-specific height-setup gate, separate Bar height EQ and full-profile-list POST writer; document evidence and remaining firmware unknowns.
- Mark v0.3.0 group control physically verified in both directions; clarify retained channel 3 label in multiroom.

## 0.3.0 — 2026-12-26

- Opt-in saved-profile activation with strict member identity and topology verification, explicit confirmation, no automatic write retries, and JSON result download.
- Static APK research identifies external height setup and saved channel codes 11/12/13; candidate labels only, no speculative height writes.
- Local REST endpoint for Home Assistant and updated research documentation.

## 0.2.0 — 2026-12-24

- Read-only Group Explorer: active topology, conservative home-theater role interpretation, unknown-code handling and follower/leader hints.
- Live topology polling with configurable intervals, event markers, bounded browser-side log and JSON downloads; ignores follower list ordering and volume-only changes.
- Add saved group profile probe, readout and change detection; profiles are separate from active groups.
- Document sanitized physical-device observations and the next authorized app-traffic research workflow. No verified Home Theater setters yet.

## 0.1.1 — 2026-12-23

- Fix JSON failure classification after a physical WiiM Ultra returned a failure status with HTTP 200.
- Prefer product project over chipset when displaying model.
- Add six source-linked read-only probes for multiroom, output, playback and RoomFit/EQ state; hardware validation pending for these additions.
- Add per-view JSON download buttons for scans, console responses, UPnP schemas, saved snapshots, diffs and observations.
- Ignore clock/date and update-check counters in filtered snapshot comparisons.

## 0.1.0 — 2026-12-23

Initial hardware-testing preview: LAN discovery and manual registration, HTTP(S) API probes, source-linked command catalog, response classification, manual console, UPnP schema inspection, SQLite observations, multi-device snapshots and nested State Diff, JSON export, local web UI. Includes automated mocked-device tests and a systemd user-service example.

Default read-only allowlist; unlisted commands require server-side experimental opt-in and per-command confirmation.
