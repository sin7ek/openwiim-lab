# Project status

- Repository: sin7ek/openwiim-lab (private initially)
- Version: 0.1.1 preview
- Port: 23913
- Target: existing OpenSurround Debian NUC, on main home LAN
- Stack: Python/FastAPI/httpx, SQLite, static vanilla JS UI
- Start: python -m openwiim_lab
- Default bind: localhost; SSH forwarding recommended
- Initial read-only scan succeeded on a physical WiiM Ultra. Validate the expanded catalog, both Pro roles and Home Theater State Diff next. The development environment itself cannot reach physical players.
- Existing OpenSurround and OpenAcoustic Lab deployments are independent and unchanged.
- See ROADMAP.md for pending work.
