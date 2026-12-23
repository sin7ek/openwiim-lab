# OpenWiiM Lab

Local, open-source research toolkit for WiiM and Linkplay APIs. Version **0.2.0** is a hardware-testing preview with active topology and live grouping research.

## Quick start (Debian/Linux)

Requires Python 3.11+ and access to the players' LAN.

```bash
git clone https://github.com/sin7ek/openwiim-lab.git
cd openwiim-lab
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m openwiim_lab
```

Open http://localhost:23913. If the lab runs on a remote Linux host, forward the port from your workstation:

```bash
ssh -N -L 23913:127.0.0.1:23913 user@SERVER_IP
```

Then open the same localhost address on that workstation. Replace `user` and `SERVER_IP` with your server's SSH username and LAN address.

For direct access from a **trusted private LAN**, use a password (username: `lab`):

```bash
read -rsp 'Lab password: ' OPENWIIM_PASSWORD; echo
export OPENWIIM_PASSWORD
.venv/bin/python -m openwiim_lab --host 0.0.0.0
```

HTTP Basic authentication without TLS does not encrypt credentials; SSH forwarding is recommended. Do not expose this service to the internet or use it on an untrusted network. Only numeric RFC1918 IPv4 devices are supported. Transport accepts device self-signed HTTPS certificates, with HTTP fallback, so the local network must be trusted.

## What is included

- SSDP discovery for media renderers, validated via Linkplay device information; manual IP entry.
- Exact, source-linked read-only API catalog (official and community-discovered commands).
- Sequential scanner and command console; JSON, acknowledgement, rejection, inconclusive and transport outcomes remain distinct.
- UPnP service descriptions, action arguments and state variables (inspection, not action execution).
- Group Explorer: active topology, separately reported saved profiles, raw group/channel codes and a read-only live event monitor with markers and JSON download.
- Multi-device snapshots with nested State Diff and optional common playback-counter filtering.
- Local SQLite observations keyed by IP, firmware and command; raw JSON export and individual result downloads from each research view.
- Responsive web UI, with Manrope / IBM Plex Mono font stacks and system fallback; no remote assets.
- Single-process service; no background scans or device changes by default.

## First Home Theater experiment

1. Discover or enter the IP addresses of your Home Theater-compatible players. Make sure SSDP multicast reaches the LAN containing those devices.
2. Run an API scan individually to see what the current firmware actually returns.
3. In **State diff**, select the relevant devices and capture a snapshot named `Stereo`.
4. Enable Home Theater in the WiiM Home app, without changing unrelated settings.
5. Capture `Home Theater`, then compare with the first snapshot. Repeat after changing just one role or setting.
6. Inspect relevant UPnP service schemas. Export privately for analysis.

Snapshots contain only catalog responses, not every internal device setting; a missing difference does not establish that the function is unavailable. Devices can change while a sequential capture is in progress. Comparison uses IP and includes UUID/firmware, so verify device identities when addresses change.

## Group Explorer and live monitoring

Select the registered group leader, then choose **Read topology** or **Start
live monitor**. The monitor queries only fixed read-only commands,
`getStatusEx`, `multiroom:getSlaveList`, and optionally
`multiroom:getnamegrouplist`. It tracks group changes, not volume or Wi-Fi
noise, and adds a baseline on every start. Mark changes made manually in
WiiM Home. Polling stops when the page is hidden or you switch lab tabs; an
in-flight request may finish. The event log is held in the browser page
(up to 200 events) and can be downloaded as JSON, but is lost on reload.
Unknown group codes remain unknown. Saved group definitions are separate
from active followers.

See [Group research](docs/GROUP_RESEARCH.md) for verified read-side codes,
limitations, a protocol research workflow and upstream handoff notes.
No Home Theater setter has been verified or enabled.

## Experimental console

The default configuration blocks all commands outside the exact read allowlist. To test a single new command, stop the server, set `OPENWIIM_EXPERIMENTAL=1`, then restart. The UI requires explicit confirmation for every unlisted command. Unknown commands may change state; avoid testing them on active playback and never assume a getter-like name is harmless. No automatic guessing or write-command batches are provided.

## Data

Default database: `data/lab.sqlite3`; override using `OPENWIIM_DB`. Data, packet captures and the default export are gitignored. Exports may contain device IDs, addresses, configuration and media metadata; review/redact before sharing. Responses are retained locally and are not sent to any external service. Delete the database only when intentionally resetting the lab.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
# Optional, with Node.js 18+: mock-DOM monitor smoke test
node tests/test_ui.js
```

The automated tests use simulated responses; physical Ultra and Pro comparisons established observed group codes; the new live explorer and saved-profile query are pending hardware validation. See [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

Independent project; not affiliated with WiiM/Linkplay. MIT license.
