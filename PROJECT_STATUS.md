# Project status

- Repository: sin7ek/openwiim-lab
- Version: 0.4.4 preview
- Port: 23913
- Target: existing OpenSurround Debian NUC, on main home LAN
- Stack: Python/FastAPI/httpx, SQLite, static vanilla JS UI
- Start: python -m openwiim_lab
- Default bind: localhost; SSH forwarding recommended
- Physical-device comparisons identified observed group types and both Pro role codes. Saved profile reads and activation in both directions have been hardware-tested. APK research identifies external height setup and codes 11–13; the opt-in lab control wrapper has been physically confirmed in both directions. New 5.1.2 research tab reads capabilities and builds an offline proposal only; APK gate targets Ultimate, Ultra firmware support remains unknown. The development environment itself cannot reach physical players.
- Existing OpenSurround and OpenAcoustic Lab deployments are independent and unchanged.
- See ROADMAP.md for pending work.

- Firmware explorer and offline PCAP analyzer added. Physical capture confirms identical candidate bodies on surround and height streams; independent height playback remains unverified. No firmware image acquired or packet playback attempted.

- v0.4.2 adds opt-in activation of existing role-13 profiles and waits for pending monitor reads before activation. Automated tests pass; the new wrapper has not yet been tested on physical players.

- v0.4.3 adds opt-in append-only height profile creation, pre-write local backup and readback verification. Mock-tested; new automatic save path not yet validated on physical hardware.

- Session capture research: WMRM role list is visible in SearchGroup, candidate clock exchanges on TCP 24012, opaque control on TCP 25012, TCP 26001 connections followed by UDP 26002 media. Session analyzer added and tested on the two private physical captures.
