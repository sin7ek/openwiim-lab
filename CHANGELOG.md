# Changelog

## 0.1.1 — 2026-12-23

- Fix JSON failure classification after a physical WiiM Ultra returned a failure status with HTTP 200.
- Prefer product project over chipset when displaying model.
- Add six source-linked read-only probes for multiroom, output, playback and RoomFit/EQ state; hardware validation pending for these additions.
- Add per-view JSON download buttons for scans, console responses, UPnP schemas, saved snapshots, diffs and observations.
- Ignore clock/date and update-check counters in filtered snapshot comparisons.

## 0.1.0 — 2026-12-23

Initial hardware-testing preview: LAN discovery and manual registration, HTTP(S) API probes, source-linked command catalog, response classification, manual console, UPnP schema inspection, SQLite observations, multi-device snapshots and nested State Diff, JSON export, local web UI. Includes automated mocked-device tests and a systemd user-service example.

Default read-only allowlist; unlisted commands require server-side experimental opt-in and per-command confirmation.
