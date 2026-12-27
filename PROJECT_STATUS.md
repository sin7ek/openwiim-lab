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

- Firmware explorer and offline PCAP analyzer added. Physical capture confirms identical candidate bodies on surround and height streams; independent height playback remains unverified. At that stage no firmware image was acquired or packet playback attempted; see the separate native stereo proof below.

- v0.4.2 adds opt-in activation of existing role-13 profiles and waits for pending monitor reads before activation. Automated tests pass; the new wrapper has not yet been tested on physical players.

- v0.4.3 adds opt-in append-only height profile creation, pre-write local backup and readback verification. Mock-tested; new automatic save path not yet validated on physical hardware.

- Session capture research: WMRM role list is visible in SearchGroup, candidate clock exchanges on TCP 24012, opaque control on TCP 25012, TCP 26001 connections followed by UDP 26002 media. Session analyzer added and tested on the two private physical captures.

- 2026-12-27 native stereo research: the isolated NUC prototype repeatedly
  played synthetic tones and recognizable local-file music in stereo on
  a Mini via TCP 26001 (44.1 kHz/320 kb/s MP3). A captured Pro control
  handshake is still required by the working reference. No-replay joins
  formed groups with empty UUID; the first 440-byte outbound control
  record sufficed to register the reference identity. The public Lab
  remains 0.4.4 and no native sender was integrated. Independent identity,
  independent receiver streams, sustained realtime playback, lossless and
  measured sync remain open. See [native stereo research](docs/NATIVE_STEREO_RESEARCH.md).

- Native control trace CLI added (offline only): seven private captures,
  11 observed TCP 25012 sessions, confirmed SYN-anchored Pro/Ultra first
  window comparison and same-master theater sessions with a single
  differing aligned block at offset 304. New fixture tests and existing
  automated tests pass; no further live playback or control writes.

- Controlled-name follow-up: single-character substitutions change 30–37
  of 64 bits in one TX1 candidate block; cross-length differences span
  40 blocks. Public sender SDK still not located. Minimal metadata-only
  discovery was negative for identity registration. Next controlled test:
  same-model/same-name master contrast, no replay. 61 Python tests and
  existing JS smoke test pass.

- Protocol analyzer added: 16 private captures, 14 eligible sessions, nine
  local TX1 difference spans of exactly eight bytes, eight cross-slot
  recurrent 8-byte blocks (none at the tested 16/32-byte phases). Local
  APK inventory finds WMRM/DES co-occurrence but jCIFS confounds the result;
  no cipher identified. 68 Python tests and JS smoke test pass. See
  [protocol analyzer](docs/PROTOCOL_ANALYZER.md).

- APK cross-reference follow-up: 211,091 definitions and 597,845 static
  caller–target edges. Group join references OkHttp, no direct selected
  crypto calls in 56 group-indicator methods, sole short crypto path
  via device-property PSK processing. Blowfish and TEA/XTEA literal
  methods in Bouncy Castle. No fixed native port constants found.
  74 Python tests and JS smoke test pass. See [APK xref research](docs/APK_XREF_RESEARCH.md).

- Legacy Arylic master successfully grouped with the WiiM Mini via normal
  hardware operation. Two clock sessions match the observed framing (173
  exchanges); TX1 is 432 bytes with a different marker, while RX1 differs
  from a historical Ultra theater capture only at aligned offset 304.
  No plaintext or media stream established in this capture. Independent
  marker mode and 76 Python tests/JS smoke test pass. See [legacy master
  research](docs/LEGACY_MASTER_RESEARCH.md).

- A31 firmware follow-up: two CRC-consistent SquashFS rootfs images;
  native libwmrm and wmrmplayer identified. Static WMRM TCP send/receive
  calls reference 3DES-ECB wrappers. Current WiiM cipher, record semantics,
  native independent identity and playback remain unverified. See
  [A31 firmware research](docs/A31_FIRMWARE_RESEARCH.md). Documentation only.

- Native A31 emulation on the NUC: original MIPS/uClibc BusyBox and an
  independent version probe (4.2) passed; WMRM init returned a non-null
  handle and deinit completed with exit 0 in an isolated sandbox. TCP
  clock/commander startup logs observed; local IPC bind failed. No live
  receiver, independent identity or playback tested. See A31 research.

- Native emulation follow-up: isolated 5-second hold confirmed TCP
  24012/25012 listen, UDP 27002 bind, local IPC bind/listen and teardown
  exit 0. Media listener and external receiver remain unverified.
