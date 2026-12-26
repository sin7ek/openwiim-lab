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
- [ ] Hardware-test the new control wrapper and HA integration
- [ ] Extended channel mapping / 5.1.2: trace device gates, height setup and payloads; compare live roles, transport and decoding (see docs/APK_RESEARCH.md)
- [ ] Standalone/deactivation and profile restoration: verify separately before enabling
- Collaborate with pywiim upstream; expose verified controls to OpenAcoustic Lab and Home Assistant
- GitHub tagged releases after hardware validation
