# Roadmap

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
- [ ] Identify actual media codec, clock and receiver session negotiation without speculative writes
- [ ] Measure acoustic delay and independently routed channel playback
- [ ] Investigate publicly available, authorized firmware images; no firmware modification
- [ ] Evaluate an isolated OpenSurround sender only after protocol and receiver support are established

- [x] Opt-in saved role-13 profile activation and pending-read-safe UI activation
- [ ] Hardware-test v0.4.2 activation wrapper in both directions including role 13

- [x] Opt-in append-only height profile creation, local backup and readback verification
- [ ] Hardware-test creation wrapper and profile preservation
- [ ] Investigate legacy device discovery/identity responses before permitting controls

- [x] Observe WMRM SearchGroup, candidate clock exchange and transport session connection sequence
- [x] Correct cross-session body comparisons and add redacted session analysis
- [ ] Verify 24012 field meanings and 25012 control message semantics using isolated captures
- [ ] Add optional pywiim read-only Audio Pro MkII adapter (physical pywiim connectivity already verified)
