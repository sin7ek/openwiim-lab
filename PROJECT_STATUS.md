# Project status

- Repository: sin7ek/openwiim-lab (initially private)
- Version: 0.2.0 preview
- Port: 23913
- Target: existing OpenSurround Debian NUC, on main home LAN
- Stack: Python/FastAPI/httpx, SQLite, static vanilla JS UI
- Start: python -m openwiim_lab
- Default bind: localhost; SSH forwarding recommended
- Physical-device comparisons identified observed group types and both Pro role codes. Next: validate the new group explorer, live monitor and saved-profile query on hardware, then investigate the write-side protocol. The development environment itself cannot reach physical players.
- Existing OpenSurround and OpenAcoustic Lab deployments are independent and unchanged.
- See ROADMAP.md for pending work.
