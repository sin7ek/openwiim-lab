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
- [ ] Hardware-validate the new monitor and saved-profile reader
- [ ] Verify Home Theater activation and role assignment commands (no speculative writes)
- Compare individual acoustic settings, PEQ, RoomFit, delay and crossover
- Expand catalog from verified real-device observations and pywiim sources
- Firmware/device comparison view; redact exports; improve snapshot field filters
- UPnP event monitor (read-only)
- Device identity migration across IP changes

## v0.3 — Protocol research and integration
- Import authorized app-traffic captures; document encrypted-traffic limitations
- Reproduce validated requests conservatively
- Collaborate with pywiim upstream; expose verified controls to OpenAcoustic Lab and Home Assistant
- GitHub tagged releases after hardware validation
