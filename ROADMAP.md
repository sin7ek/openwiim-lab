# Roadmap

## OpenSurround Cinema — experimental PCM ingress (2026-12-30)

- [x] Isolated raw PCM TCP client/fixture, explicit slot mapping, bounded queue, silence on loss/rebuffer, diagnostic JSON and opt-in shared-phase queue correction. Sixteen isolated tests pass; no physical validation.
- [x] Correct accumulating pacing loss exposed by the loaded NUC; absolute slots, bounded catch-up, explicit misses and optional vectorized PCM. Revised local 10 s stdlib and 30 s NumPy adaptive loopbacks pass.
- [x] NUC 30 s off/adaptive A/B: both exact output timeline, zero runtime discards/underruns/overruns/late blocks (discard output); workload not independently measured.
- [x] Add source-clock offset and deterministic jitter fixture, signed active correction telemetry, and five-minute virtual drift tests (±250 ppm). A short actual loopback smoke test passes.
- [ ] NUC long-duration ±250 ppm A/B with jitter; repeat under idle and representative load before choosing adaptive correction defaults.
- [x] Document modular eARC hardware options: VIM3L reference, dedicated receiver + Pi 5/CM5 or i.MX8M Plus, and XMOS USB bridge.
- [ ] Verify NUC Pulse path and real six-channel eARC source; compare timing with and without correction and capture physical output.
- [ ] Plex HTPC decode and AV-sync test; ALSA/UAC2 and framed/Rust transport; safe source-selection UI and CEC handback.
- [ ] Preserve multichannel layout and 24-bit precision through a new pipeline; dedicated bass management, measurement and later native object rendering research.

See [PCM ingress](docs/PCM_INGRESS.md) and [eARC hardware](docs/EARC_HARDWARE.md).

## Current priority — 2026-12-29

- [x] V6: 120 s four-peer live FIFO transport with exact PCM hashes and shared candidate timestamps.
- [x] V7.1: independent input and virtual renderer buffer controls; short hardware sweeps.
- [x] V7.2: 120 s live stereo-to-pair rotation; owner reports no perceived gaps.
- [x] V7.2: 120 s individual-channel rotation, 119 handoffs, 4/4 exact wire payloads, zero virtual starvation and sender stamp glitches. Acoustic alignment remains open.
- [x] V7.3 / Lab 0.13.3: implement six-phase overnight scheduler, quiet-volume guard, eight-channel local Pulse monitor and compact aggregate evidence.
- [ ] Validate an actual eight-channel local Pulse graph on the NUC; smoke-test the new scheduler, then run [night soak](NIGHT_SOAK.md) with the 4-block/8192-frame reference and controlled shorter-buffer comparisons.
- [ ] Analyze long-run payload, source delivery, clock, buffer and receiver-log evidence; investigate the 337 ms record-availability outlier without equating it with acoustic latency.
- [ ] Add night-test scheduling and progress/aggregate comparison to the UI (currently CLI, ordinary runs visible in UI).
- [ ] Measure inter-speaker timing and end-to-end latency with UMIK-1; calibrate individual channels and LFE/bass management.
- [ ] True multichannel media/TV input and persistent operation with clock adaptation, clean recovery and rejoin.
- [ ] Hybrid Rust and Android receiver transport on a shared presentation timeline; separately evaluate LC3plus HR and native WiiM output timing.

See [research findings](docs/PCM_RESEARCH_RESULTS.md) for measured evidence and limitations. The older sections preserve milestones and historical open research questions.

## v0.1.0 — Initial preview
- [x] SSDP and manual IP validation
- [x] API catalog, scanner, console, raw responses
- [x] UPnP schema explorer
- [x] Multi-device State Diff, firmware-specific observations, data export
- [ ] Validate with physical WiiM Ultra, Pro and Mini (HTTP/HTTPS, wired and wireless)

## v0.2 — Real-device research
- [x] Observe and document active group types, center and surround assignments on Ultra/Pro
- [x] Read-only Group Explorer and live topology monitor with marker/export workflow
- [x] Add saved-profile read probe and sanitized research documentation
- [x] Hardware-validate the new monitor and saved-profile reader
- [x] Verify existing Home Theater and multiroom profile activation (no speculative writes)
- [ ] Verify creation and role-assignment commands
- Compare individual acoustic settings, PEQ, RoomFit, delay and crossover
- Expand catalog from verified real-device observations and pywiim sources
- Firmware/device comparison view; redact exports; improve snapshot field filters
- UPnP event monitor (read-only)
- Device identity migration across IP changes

## v0.3 — Protocol research and integration
- Import authorized app-traffic captures; document encrypted-traffic limitations
- [x] Reproduce verified existing-profile activation with opt-in UI and REST endpoint
- [x] Hardware-test the group control wrapper in both directions
- [ ] Hardware-test HA integration
- [x] Extended channel mapping: trace product gates, height role creation and save transport
- [x] Read-only capability research tab and offline role-13 preview
- [ ] Validate getter responses, compare live roles, placement setter, transport and decoding (see docs/EXTENDED_CHANNELS.md)
- [ ] Standalone/deactivation and profile restoration: verify separately before enabling
- Collaborate with pywiim upstream; expose verified controls to OpenAcoustic Lab and Home Assistant
- GitHub tagged releases after hardware validation


## v0.4 — Evidence-driven transport research
- [x] Read-only firmware component and OTA status comparison with redacted export
- [x] Analyze classic Ethernet PCAP, header hypothesis, stream timing and aligned body comparison
- [x] Document role-13 activation and negative independent-height listening result
- [ ] Capture full leader/receiver negotiation on owned hardware, compare controlled sources
- [x] Identify the observed media codec with strong offline evidence (LC3plus HR, 48 kHz, 10 ms, two 200-byte blocks)
- [ ] Verify device codec negotiation and clock/session semantics without speculative writes
- [ ] Measure acoustic delay and independently routed channel playback
- [x] Inspect owner-supplied legacy A31 firmware offline; no firmware modification. See [A31 firmware research](docs/A31_FIRMWARE_RESEARCH.md).
- [x] Identify legacy native WMRM TCP command cipher call references (3DES-ECB); current WiiM usage and captured record semantics not verified.
- [x] Offline NUC QEMU native WMRM version call and bounded master init/deinit proof (exit 0); IPC bind not yet healthy.
- [x] Verify offline socket binds/listens: TCP 24012/25012, UDP 27002, local IPC; clean exit.
- [x] Verify independent loopback clock client: three valid synthetic 32-byte exchanges, exit 0.
- [ ] Verify command client and callback ABI; media listener and live receiver not yet tested.
- [x] Observe own-identity OpenSurround-Lab in Windows WiiM Home device list with read-only metadata/status and SOAP getter; no playback.
- [ ] Verify Android visibility and read-only device selection/settings; then connect native backend separately.
- [x] Isolated native stereo sender proof on a spare Mini using a recorded reference handshake (MP3/TCP; not LC3plus/UDP).
- [ ] Establish generic sender support and integration after independent identity and timing validation

- [x] Opt-in saved role-13 profile activation and pending-read-safe UI activation
- [ ] Hardware-test v0.4.2 activation wrapper in both directions including role 13

- [x] Opt-in append-only height profile creation, local backup and readback verification
- [ ] Hardware-test creation wrapper and profile preservation
- [ ] Investigate legacy device discovery/identity responses before permitting controls

- [x] Observe WMRM SearchGroup, candidate clock exchange and transport session connection sequence
- [x] Correct cross-session body comparisons and add redacted session analysis
- [ ] Verify 24012 field meanings and 25012 control message semantics using isolated captures
- [ ] Add optional pywiim read-only Audio Pro MkII adapter (physical pywiim connectivity already verified)
- [x] Add optional pywiim group audio delay CLI and catalog read, normalize WMRM 4.2 scalar and 4.3 object responses.
- [ ] Verify explicit leadtime writes, accepted range/units, persistence and effects on group start/buffering and measured sync on physical devices.

## v0.5 — Measured channel transport and interoperability (proposed)
- [x] Verify hardware port mirroring and simultaneously compare all three receivers on owned hardware.
- [x] Cross-check two independent 200-byte blocks against synthetic LC3plus HR silence and liblc3 decoder status across five captures (see [transport research](docs/TRANSPORT_RESEARCH.md)).
- [x] Add optional offline codec diagnostics and aggregate per-half activity/equality; bounded local PCAP input, no retained or exported media, no mandatory decoder dependency.
- [ ] Add time-window channel analysis and review web upload limit independently.
- [ ] Capture labeled, locally generated eight-channel PCM and 5.1 AC3 tests; verify receiver channel order, source acceptance, and actual acoustic output.
- [ ] Decode TCP 25012 message structure and service lifecycle independently of the audio codec; initial record identity effect and differential block structure established; preserve existing safety gates.
- [x] Implement and test synthetic-only LC3plus HR encoder roundtrip (`python -m openwiim_lab.lc3plus`).
- [ ] Evaluate resource cost on NUC and codec licensing before live sender work.
- [ ] DLNA/UPnP DMR discovery and advertised protocol/capability comparison (WiiM, legacy Audio Pro and Arylic); independent renderer playback/clock tests in OpenSurround's opt-in transport PoC. No multiroom sync claim without acoustic measurements.
- [ ] Feed verified control and transport capabilities into OpenSurround's adapter architecture; flexible layouts up to 9.4.6 are a software design target, not a WiiM firmware feature.

## Native stereo PoC — research milestones (2026-12-27)

See [native stereo and identity research](docs/NATIVE_STEREO_RESEARCH.md).
These research milestones are not release-version commitments.

- [x] M1: repeated audible native MP3 tone injection to a single spare Mini.
- [x] M2: repeat stereo test pattern (practical listening pass; objective channel separation still pending).
- [x] M3: recognizable stereo music from a local FLAC source transcoded to MP3.
- [x] M4a: isolate identity registration to first 440-byte outbound record; no-replay Join API and SearchGroup controls verified.
- [x] M4b offline baseline: SYN-aware TCP 25012 window comparisons, including a one-block difference at offset 304 across three same-master theater sessions.
- [x] M4b candidate framing: common eight-byte marker across five SYN-anchored bidirectional sessions; recover Pro stereo candidate record sizes and distinguish Ultra stereo/theater sequences.
- [x] M4b controlled A1/A2 baseline: two fresh Pro-to-Mini idle joins; both initial 440-byte windows identical in each direction (55/55 blocks), no gaps or overlaps.
- [x] M4b equal-length display-name A/B/A contrast: exactly one name-sensitive 8-byte master block at offset 112, baseline restored byte-for-byte; offset 304 unchanged.
- [x] M4b position/length contrast: six-character name edits affect only offset 112; eight/nine-character extensions preserve first 120 bytes but change all aligned blocks thereafter.
- [x] M4b shifted alignment check: no suffix matches at ±8/±16 or zero shift for longer names; first marker-bounded candidate remains 440 bytes in all five captures.
- [x] M4b same-length 8/9-character contrasts: only offset 120 changes at each fixed length, all cross-length pairs differ from 120 onwards.
- [x] M4b private offline full-record matrix: 16 captures, 14 eligible sessions, 91 pairs; TX2–4 invariant across nine name variants, TX3/4 exact stereo/theater families.
- [x] M4b first SDK explicit-IP/UUID JoinGroup probe: OK and clock/control connections, UUID empty, original guard stops on current RX1 signature (matches all nine controlled captures); no control/audio sent.
- [x] M4b paired current-signature no-replay SDK and ordinary JoinGroupMaster: 70/71 clock responses, empty master UUID in both; SDK standalone at post-disconnect checkpoint.
- [x] M4b filtered discovery observation: no extra receiver-initiated TCP to NUC during SDK no-replay join; receiver advertises its own _linkplay._tcp mDNS and other services.
- [x] M4b resolve Linkplay DNS-SD schema on eight devices: SRV 59152, bootid/upnp/security/MAC/uuid TXT, name as service instance.
- [x] M4b verify plain HTTP /description.xml at advertised port 59152; contains friendlyName and both UDN and short ID.
- [x] Implement optional metadata-only own-identity HTTP/mDNS probe (no control/audio, no vendor security claim).
- [x] Hardware-test temporary lab-name advertisement: own instance and HTTP description visible; SDK no-replay join still empty master UUID, no receiver HTTP request reported. Minimal metadata route negative; defer further variations.
- [x] M4b bit-distance comparison: one-character changes diffuse to 30–37 of 64 bits in one aligned block; length changes affect 40 blocks. No cipher identified.
- [x] M4b offline protocol analyzer: width/phase sweep, cross-slot recurrence, entropy, bounded APK/XAPK indicator inventory; run on 16 captures and four DEX/17 ELF members.
- [x] M4b bounded static APK call-site review: 211,091 defined methods, 56 group-indicator roots, no direct crypto reference, explicit join-to-OkHttp path; Blowfish/TEA literals in Bouncy Castle. No cipher identified.
- [ ] M4b prioritize supported WMRM sender documentation or authorized device-side firmware source investigation; static APK references favor a control-client role.
- [x] M4b legacy Arylic master interoperability with WiiM Mini: 432-byte first master candidate, distinct directional marker, repeated sessions and clock framing; no plaintext evidence.
- [ ] M4b legacy master same-length name A/B/A comparison (firmware metadata already recorded); independent-marker analyzer available.
- [ ] M4b same-model, same-name hardware master A/B/A contrast with matching settings and constant receiver; passive control capture only.
- [ ] M4b focus on TX1 identity semantics and supported SDK/firmware documentation; validate independent identity generation and session lifecycle without speculative live mutation.
- [ ] M4b: identify the offset-304 field, validate control framing/semantics and generate a valid independent master identity; distinguish firmware and app roles.
- [x] M4c: simultaneous separate PCM payloads on one shared timeline; four-receiver wire verification on hardware.
- [ ] M4c: verify independent acoustic/electrical output and measured alignment.
- [x] M5: bounded continuous realtime streaming (120 s live hardware reference).
- [ ] M5: sustained operation, rollover, teardown and recovery.
- [x] M6: native PCM payload verification at 48 kHz on four receivers; distinct from MP3 and offline LC3plus.
- [ ] M6: verify physical output and investigate modern native high-resolution/lossless modes.
- [ ] M7: measure per-receiver latency, clock drift and alignment; clock responses already observed.
- [ ] M8: OpenSurround 5.1.2 channel routing and integration.
- [ ] M9: investigate 7.2.4 as experimental software layout, not a firmware capability.
- [ ] Keep private replay fixtures and captures outside Git; integrate only independently validated, safe controls.

## SDK and persistent group interoperability
- [x] Observe Lab-created stored profiles advertised in Spotify Connect on real WiiM hardware; no independent height playback implied.
- [x] Verify device aliases with local read-only Spotify ZeroConf getInfo (six group aliases and one standalone alias on the Ultra; names match observed picker).
- [x] Correlate all six group alias names with saved-profile API data (four type 3, two type 0; standalone has no match).
- [x] Confirm alias schema: name, id and isGroup are non-null strings; all seven IDs are one character long.
- [x] Observe unique sequential alias selectors 1–7 (standalone 1) in one discovery snapshot.
- [x] Observe two role-13 topology activations and one removal during device-reported Spotify playback, with matching saved-profile ID transitions and one pending-topology sample.
- [x] Confirm operator switched exclusively in Spotify, without WiiM Home; role-13 profile switching verified during device-reported Spotify playback.
- [ ] Establish selector stability/mapping and verify actual acoustic output. Initial 72-second standalone observation retained separately.
- [ ] Request/inspect authorized Linkplay or WiiM developer SDK and WMRM master/transport documentation; identify supported platforms, codec and licensing scope.
- [ ] Compare SDK capabilities against our independent-receiver/sync requirements and the existing pywiim control track.
- See [SDK research](docs/SDK_RESEARCH.md).

## Firmware archive cross-reference

- Compare advertised WMRM versions to static ELF code families from OpenLinkplay Lab. The A31 v4.2 library has been observed with identical machine code across several OEM build dates; this is not evidence of v4.3 compatibility.
- Validate 5.1.2 profile deletion on an inactive test profile, with backup and readback.

## Diagnostics and Master V2 integration (2026-12-29)
- [x] Local diagnostics workspace: fixed device log download, optional local decoder, WMRM session summary and exports.
- [x] Import Master V2 TCP PCAPs and sender run JSONs into the UI.
- [ ] Hardware-verify fixed experimental syslog-refresh command and fresh downloads on Ultra, Pro and Mini; Pro archive structure and stale file confirmed.
- [x] Associate captured first media and unique receiver log timestamp/rate, flag stale/missing diagnostics; hardware clock validation remains pending.
- [x] Opt-in bounded Master V2 test form, automatic non-root filtered dumpcap, stop and local run evidence bundle. No arbitrary or privileged shell commands.
- [x] Private per-test evidence bundles and persistent run history.
- [ ] Compare multiple automated runs across hardware and add custom research labels/matrices.
- [ ] Promote the 8192-frame absolute-pacing MP3 prototype after multi-receiver playback and measured synchronization.
- [ ] Compare native modern PCM references with A31 PCM on Pro/Mini; receiver initialization remains unresolved.
- [ ] Integrate UMIK-1 acoustic checks and independent channel-routing verification before any 5.1.2 playback claim.


## Maintenance and PCM format research

- [x] Opt-in fast-forward UI update and supervised restart; local rotating service log and receiver/test text viewers (0.8.0).
- [ ] Hardware validation of live UI update/restart on the NUC; manual recovery when dependency changes or service startup fails.
- [ ] Isolate the native WMRM PCM media header at its emission path and test nominal 44,100 versus candidate 4,410 rate marker without changing true sample count or timebase. Confirm receiver format, cache-empty events, complete TCP capture and audible/acoustic results before any adoption. Repeat with 48,000/4,800 if informative.


### Master V4 follow-up
- [x] Bounded 8-channel input + per-channel gain/delay and PCAP evidence.
- [x] Verify four-receiver real-time FIFO path (V6, exact wire payloads).
- [ ] Independently verify file and genuine multichannel media/TV capture on hardware.
- [ ] Measure UMIK-1 acoustic output timing and calibrate delays.
- [ ] Continuous live source clock adaptation and OpenSurround integration.

- Hardware-validate the V4.1 theater matrix (C-only center, LFE on front stereo),
  inspect decoded Center logs after retries, then measure relative acoustic delays
  and confirm physical subwoofer bass management using the UMIK-1.

### Experimental V5 long-run diagnostics (0.11.0)

Update the Lab (main) and Master (`experiment/master-v2`) in System & updates before starting a test. In Audio tests, choose V5, all desired distinct pairs, 48 kHz PCM and 120 s for a smoke test, then 600/1800/3600 s. Select the home-theater matrix for LFE on the fronts and mono center. V5 only accepts generated periodic diagnostics with zero per-channel delay; V4.1 remains the reference for short external-source tests. Check volume manually. Do not update either checkout or restart the Lab during a test.

V5 uses one 8 s fixture with continuous native sample numbering, not repeated join/disconnect cycles. For a 60-minute four-peer run reserve about 6 GiB free on the NUC. Each peer capture is written locally and verified sequentially; no full-size evidence ZIP is created for V5. Use **Download compact ZIP** after the run. The summary contains sender and wire statistics, payload hashes, status and syslog-analysis results, but no raw receiver archives or PCAPs. Local IPs/device names are present. Original files remain available individually. Raw syslogs may rotate; matched log sessions and acoustic sync are not established by payload verification. The streaming verifier checks every PCM record, while cross-peer capture timestamps and candidate metadata are sampled every 64 records/buckets. A 60-second status poll records group and player status without making playback decisions. First prove a short V5 run on hardware before the hour soak. Permanent live service and receiver reconnect/recovery are subsequent milestones.

### V6 bounded live input and hybrid OpenSurround receivers

- [x] Experimental V6 ring transport and Lab integration, retaining the V5
  native clock and exact source/capture hashes. Four-peer physical
  diagnostic transport smoke test passed (120 s, full payload verification,
  matching 48 kHz renderer sessions, no logged underruns/XRUN/sync loss).
  Acoustic output timing remains unmeasured.
- [x] Physical four-peer live FIFO transport and paced fixture validation at 120 s.
- [ ] Real TV/PC multichannel input (source layout/clock verification first).
- [ ] Hybrid OpenSurround receiver transport: prioritize the existing
  native Rust low-latency transport/receiver research, not Sendspin as the
  cinema path. Preserve the Android management/device-owner workflow;
  Sendspin remains an optional music/reference transport. Map the common
  presentation sample index into each transport's monotonic clock;
  measure actual Android output position against WiiM timing, buffer health,
  late frames, drift and acoustic impulses. Evaluate latency and jitter
  tradeoffs with measured evidence; no claim of low latency from byte hashes.
- [ ] Explicit receiver type, per-endpoint channel matrix and calibration
  (including mono center, dedicated LFE/sub and height); no dependence on
  a WiiM Home discovery identity for Android in the first stage.
- [ ] Optional native WMRM receiver research (separate milestone): study the
  observed owned-device media, control and clock lifecycle, implement an
  independent endpoint only after protocol tests, and validate discovery
  separately. Do not equate Android Sendspin support with WiiM Home
  grouping or claim compatibility without a real-device test.
- [ ] True bass management: separate LFE from redirected low-frequency
  content, configurable crossover, gain/headroom and delay; test Ultra
  sub output with known front-only/LFE-only fixtures and real measurements.
