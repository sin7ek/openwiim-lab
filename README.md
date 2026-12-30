# OpenWiiM Lab

## Experimental PCM ingress (separate branch)

The `experiment/pcm-ingress` branch contains an opt-in fixed-format PCM TCP client, channel mapper and loopback source for the existing eight-channel V7 Pulse monitor. No device changes or service restart are needed for offline checks. See [PCM ingress setup and test plan](docs/PCM_INGRESS.md) and [eARC hardware feasibility](docs/EARC_HARDWARE.md). Sixteen isolated tests pass, including loopback, exact scheduled frame accounting, vectorized PCM equivalence, no-source failure detection and a five-minute virtual independent-clock simulation. The owner's revised NUC A/B tests (30 s each, NumPy, off/adaptive) produced exactly 1,440,000 output frames each, zero overruns/underruns/runtime discards/late or missed blocks; mean PCM processing CPU time was 0.258/0.597 ms per 10 ms block. The new fixture supports signed source-clock offsets and bounded deterministic jitter; real long-duration clock-offset trials on the NUC, actual Pulse capture, eARC/WiiM playback and A/V synchronization remain open.

Local, open-source research toolkit for WiiM and Linkplay APIs. Version **0.13.5** is a hardware-testing preview with active topology and live grouping research.

## Current milestone — four-receiver live PCM (2026-12-29)

**V7.2 hardware reference:** 48 kHz PCM delivered to four WiiM receivers from
one shared software-master timeline. Both 2-second receiver-pair rotation
and 1-second individual-channel rotation have complete 120-second digital
results (5,760,000 frames per receiver, all four payload hashes matching).
The owner reported gapless-sounding receiver-pair handoffs. Individual-channel
rotation recorded 119 handoffs with zero virtual starvation and sender stamp
glitches. Acoustic latency/synchrony and true 5.1.2 playback remain unmeasured.

**V7.3 / Lab 0.13.5:** six-phase overnight buffer sweep and explicit local
eight-channel Pulse monitor are implemented. The six-run fixture soak completed on owner hardware, six first-attempt passes, 24 verified stereo PCM streams, zero virtual starvation and three local stamp-glitch lines. Low Latency Soak splits the next investigation into four- and two-hour blocks; new combined buffers and live multichannel input need hardware validation.

- [Research findings and measured results](docs/PCM_RESEARCH_RESULTS.md)
- [Project status and previous experiments](PROJECT_STATUS.md)
- [Roadmap](ROADMAP.md)
- [Changelog](CHANGELOG.md)
- [Night soak and multichannel PulseAudio setup](NIGHT_SOAK.md)
- [Experimental Master implementation and research notes](https://github.com/sin7ek/openwiim-lab/tree/experiment/master-v2)

## Earlier research milestone — native stereo playback (2026-12-27)

An isolated software-master experiment on the owner's Debian NUC repeatedly
played native MP3 test tones and recognizable stereo music on a WiiM Mini
using TCP 26001 and a recorded Pro control handshake. The first 440-byte
outbound control record was sufficient to register the reference master
identity; Join API or SearchGroup alone left the master UUID empty.
At that point this was a hardware proof of concept, not a shipped sender.
The later four-receiver PCM work above extends the experiment; permanent
operation and measured acoustic sync remain open. The earlier LC3plus HR/UDP result is a separate research mode.
See [native stereo and master identity research](docs/NATIVE_STEREO_RESEARCH.md).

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

## Remove an experimental 5.1.2 profile

With the existing group/height/profile-write opt-ins enabled, open Group explorer,
select the leader and read saved profiles. **Delete test profile** appears only
for inactive Home Theater profiles named `OpenWiiM 5.1.2…` containing role 13.
Activate a different profile first if necessary. A fresh preview and explicit
confirmation precede a single full-list save. The original list is backed up
beside the database under `profile-backups/`; the remaining entries and active
topology are read back. No activation, ungroup, automatic retry or rollback is
sent. This is tested with mocked device responses; hardware deletion is not yet
verified. Keep the backup if a readback is inconclusive.

Firmware explorer now reports the advertised hardware, release, WMRM version,
sub-version, capability value and OTA API/interface version. The redacted JSON
export excludes addresses and identifiers. These fields are not proof of
cross-version synchronization or codec support.

Firmware explorer also accepts a classic Ethernet PCAP for bounded offline OTA
host discovery (DNS queries and complete TLS ClientHello SNI). Only selected
vendor/cloud domain suffixes are shown and opaque IDs are masked. No URLs,
credentials, IP addresses, decryption or live queries; host evidence alone does
not prove a firmware download.

## Group audio delay (experimental)

The read-only API catalog includes `multiroom:ConfigGet:leadtime`. For
Audio Pro MkII devices requiring mTLS, use the optional pywiim CLI from
the repository root with an existing pywiim environment:

```bash
/path/to/pywiim/.venv/bin/python -m openwiim_lab.leadtime 192.168.1.50
```

Reads are the default. The separate CLI has an explicitly confirmed,
compare-before-write setter for observed trial values only; no web UI write
is exposed. See [leadtime research and precautions](docs/LEADTIME_RESEARCH.md).
The web transport itself does not yet support Audio Pro mTLS.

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
Saved-profile activation is hardware-verified in both directions between
multiroom and Home Theater. See [APK research](docs/APK_RESEARCH.md) for
channel definitions, evidence levels and 5.1.2 research.

## Group Control (opt-in)

Register the leader and all profile members first. Stop the lab, then start:

```bash
export OPENWIIM_GROUP_CONTROL=1
.venv/bin/python -m openwiim_lab
```

For direct LAN access also set the password as described above and add
`--host 0.0.0.0`. In Group Explorer, read the leader with saved profiles
included, then confirm **Activate** on an existing profile. The lab sends
one request, polls for matching current profile, group type, member UUIDs
and roles, and reports verified or unverified. It never retries a write
automatically. Download the activation result for troubleshooting.
Playback/group membership may change. Unknown roles, unsupported modes,
missing or ambiguous member identities and followers are refused.

Home Assistant / REST clients can use the same local endpoint:

```bash
curl -u lab -X POST http://localhost:23913/api/groups/activate \
  -H 'Content-Type: application/json' \
  -d '{"ip":"192.168.10.10","group_id":"REPLACE_WITH_SAVED_ID","confirm":true}'
```

Replace the example IP and ID with the registered leader and saved ID.
Omit `-u lab` only if no password is configured on localhost. Check
`verified` in the response: HTTP success alone does not establish activation.
The wrapper was physically confirmed for Home Theater and multiroom in both directions, and has automated mock tests.

### Experimental saved height pair activation (0.4.2)

To activate an **existing** type-3 profile with role 13, opt in separately:

```bash
export OPENWIIM_GROUP_CONTROL=1
export OPENWIIM_HEIGHT_CONTROL=1
.venv/bin/python -m openwiim_lab
```

The standard saved-profile button becomes available for role 13, with an explicit
experimental confirmation. Role 13 membership was hardware-verified via the
manual activation API; independent height audio was not verified. Roles 11/12
and other unverified roles remain blocked. No profile creation or editing is
enabled by this switch. Both options are off by default. When an activation is
confirmed during monitoring, polling stops, the log is retained, and any pending
read finishes before the single activation request; restart monitoring manually
if needed. The wrapper verifies the active profile and exact member roles.

## 5.1.2 research (read-only by default)

Open **5.1.2 research**, select a registered device, and choose
**Read capabilities**. Download the JSON before switching devices.
This uses a separate fixed list of app-traced getters; responses on
actual devices remain to be tested. The bundled APK limits its external
height setup to the internal WiiM_Ultimate project; the firmware capability
of other models remains unknown.

For an offline configuration experiment, select a saved Home Theater
profile and a different registered device, then choose **Build dry run**.
This produces a proposed copy with height pair role 13 and the untouched
original profile-list response for private download. A dry run never writes,
saves or activates a profile.

### Create an additional height profile (0.4.3, experimental)

Enable all three switches to show the separate save action:

```bash
export OPENWIIM_GROUP_CONTROL=1
export OPENWIIM_HEIGHT_CONTROL=1
export OPENWIIM_PROFILE_WRITE=1
.venv/bin/python -m openwiim_lab
```

Select the original two-follower Home Theater profile, choose a registered
height receiver, build a fresh dry run, enter a unique name and explicitly
confirm **Create height profile**. A new profile ID is generated at save time.
A private backup is written beside the database in `profile-backups/` before
the single raw POST. The existing list and identities are checked again; the
result checks exact preservation of previous entries and the current profile.
Download the save result JSON. The new profile is never automatically activated;
use Group explorer separately. No overwrite, delete, auto-restore or write retry.
Firmware does not provide an atomic compare-and-swap; avoid editing groups in
WiiM Home during the operation. If readback is unverified, stop and inspect.
This wrapper is mock-tested, not yet tested on physical hardware.

See [Extended channel research](docs/EXTENDED_CHANNELS.md) for product
gates, POST save transport, height role IDs and next experiments.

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

The automated tests use simulated responses; physical Ultra and Pro comparisons established observed group codes; the live explorer, saved-profile query and underlying activation command have been tested on hardware; the new research probes still need hardware validation. See [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

Independent project; not affiliated with WiiM/Linkplay. MIT license.


## Firmware and transport research (0.4.1)

- Firmware explorer reads two fixed OTA metadata/status getters on registered,
  identity-checked devices. It does not initiate updates or contact the OTA
  service. Downloaded reports omit device IDs, MACs, names and addresses.
- Transport analyzer accepts classic Ethernet PCAP (16 MiB, 100,000 packets,
  16 streams maximum); recognizes observed IPv4 UDP port 26002 framing.
  It compares sequence/tick-aligned candidate data bodies and reports packet
  sizes, capture timing and candidate bitrate. Downloaded reports omit endpoints
  and payload bytes. Captures are processed in memory, not persisted.
- See [transport research](docs/TRANSPORT_RESEARCH.md) for the actual Ultra/Pro/Mini
  experiment. Role 13 activation is verified; independent height output is not.

### Session analysis (0.4.4)

Transport Analyzer also summarizes observed SearchGroup announcements and
selected TCP ports 18008/24012/25012/26001, with candidate clock exchanges.
Exports omit raw payloads and endpoint addresses. Stream comparisons now
require separate receivers and sequence/tick matches within a 250 ms capture
window, preventing false comparisons across successive same-receiver sessions.
No TCP reassembly or decryption. See [transport research](docs/TRANSPORT_RESEARCH.md).

## Offline LC3plus HR diagnostics (experimental)

On Debian, install `liblc3-1` (HR API required). No Python dependency or changes to the running Lab server.

```bash
sudo apt install liblc3-1
.venv/bin/python -m openwiim_lab.lc3plus
.venv/bin/python -m openwiim_lab.lc3plus --pcap data/research/wiim-mirror-all.pcap
```

The offline self-test tests two independent 200-byte, 48 kHz/10 ms mono frames with synthetic tones. The optional local capture mode reads up to 64 MiB/100,000 packets of classic Ethernet PCAP and reports aggregate decode status, half equality and activity without exporting audio or device identifiers. The largest research capture returned 65,118 accepted blocks and zero nonzero decoder statuses. This is strong codec evidence, not proof of actual receiver playback, channel assignment or protocol support. No live sender, decoding service, or firmware modification. Review codec licensing before distribution.

### Offline native control trace

Compare private classic Ethernet captures without exporting endpoints, raw
payloads or fingerprints. The CLI reassembles observed TCP 25012 windows,
checks gaps/conflicting retransmissions, and reports aggregate block
comparisons. It does not decode record framing, touch hardware or change
the web analyzer.

```bash
.venv/bin/python -m openwiim_lab.control_trace data/research/wiim-pro-stereo-control.pcap data/research/wiim-stereo-control-bidir.pcap
```

See [native stereo research](docs/NATIVE_STEREO_RESEARCH.md#8-reassembled-control-trace-follow-up--2026-12-27).

### Offline protocol analyzer

Sweep candidate block sizes/phases, count recurrence, entropy and optionally
inventory fixed WMRM/crypto indicators in a local APK/XAPK. No live sender,
key search, decryption or app execution. See [protocol analyzer research and usage](docs/PROTOCOL_ANALYZER.md).

```bash
python3 -m openwiim_lab.protocol_analyzer evidence/handshake-matrix/*.pcap
```

### Offline APK cross-reference analysis

```bash
python3 -m openwiim_lab.dex_xref /path/to/WiiM-Home.xapk
```

See [APK method-reference research](docs/APK_XREF_RESEARCH.md). Static
DEX references only, no APK execution, keys, or network activity.

Legacy master captures with different receiver/master initial markers:

```bash
python3 -m openwiim_lab.handshake_trace --independent-markers evidence/legacy-master/arylic-mini.pcap evidence/handshake-matrix/A1.pcap
```

See [legacy master research](docs/LEGACY_MASTER_RESEARCH.md).

## Diagnostics (0.6+)

The **Diagnostics** page brings the experimental receiver, wire and sender
measurements together without starting playback, altering groups or running
privileged packet capture from the browser.

- **Receiver syslog:** choose a registered player and fetch its current
  `/data/sys.log` archive. The device identity is rechecked. By default this reads
  the existing archive; a successful download does not prove that it is fresh.
  Optional experimental refresh sends the fixed local `getsyslog` request,
  but hardware support varies and acknowledgement alone does not establish freshness.
  Alternatively import a saved log. Analyze the most recent 100 complete or
  incomplete WMRM sessions, packet and renderer rates, dmix rates, ALSA underrun
  lines, cache-empty/resumed events, and the observed factor-of-ten rate mismatch.
- **Master V2 TCP capture:** upload classic Ethernet PCAP (up to 64 MiB).
  Reports use observed A31-family TCP ports 24012/26001 and candidate stereo
  PCM/MP3 framing, sample positions and timing metadata. Unsupported, truncated
  or conflicting streams are not inferred. No payload export or playback.
- **Master V2 run comparison:** upload up to twelve raw experiment JSONs
  (2 MB each) from the experimental branch. Compare completion residual, sample
  residual span, virtual queue underruns, capacity, polling and sender stamp
  glitches. Receiver verification flags are self-reported. Export aggregate
  summaries. Neither the wire report nor sender success establishes acoustic sync.

### Optional private decoder setup

Plain timestamped logs, gzip logs and TAR/gzip-TAR archives with a regular
`sys.log` or `application.log` member work without a mask. Some device logs use an observed repeating
10 KiB encoding, not a standardized public archive format. The lab accepts a
locally configured mask only; no key, mask, binary or private log is bundled.

If you have the **exact matching original encoded archive and its decoded
gzip-TAR archive** from your own device, put both files outside the repository
or in ignored `data/`. Calibrate once:

```bash
cd ~/openwiim-lab
mkdir -p data
.venv/bin/python -m openwiim_lab.syslog learn-mask \
  /path/to/wiim-buiten-sys.log \
  /path/to/wiim-buiten-sys-decoded.tar.gz \
  data/syslog-mask.bin
```

This verifies the complete matching reference pair and the decoded gzip/TAR
before writing a new private file (0600, no overwrite). With the default
database location the UI detects it automatically; otherwise use
`OPENWIIM_SYSLOG_MASK_FILE` or place `syslog-mask.bin` next to the database.
If the format differs, the mask is missing, or gzip validation fails, the
decoder refuses it. An already decoded diagnostic log can still be imported.
Never commit the mask or original logs. The `data/` directory and diagnostic
files are gitignored.

The archive download and decoder are limited to 16 MiB input, 64 MiB unpacked;
only regular `sys.log` or `application.log` entries are read from archives, never extracted to disk.
The browser holds the original only until the next import or page reload.
Downloading original or decoded text requires confirmation since it may contain
private addresses, network data, media metadata or other sensitive material.
The summary deliberately excludes actual log lines, credentials and identifiers.
Use the existing password-protected LAN deployment or SSH tunnel.

Live tcpdump remains an explicit shell operation; no sudo or capture service
is exposed through the UI. A matching PCAP and receiver syslog are needed for
objective interpretation of each run.

## Audio tests (0.7.0)

The **Audio tests** page runs the existing experimental Master V2 checkout as a
child on the NUC. It is disabled by default; enable it only for your own test
devices and authenticated LAN lab or localhost/SSH tunnel. Do not run the web
app as root. The existing Master V2 CLI retains its named-idle-device preflight,
maximum volume limit and firmware read-only checks.

One-time prerequisites (Debian NUC):

```bash
cd ~/openwiim-lab
git pull --ff-only
cd ~/openwiim-master-v2
git pull --ff-only origin experiment/master-v2

sudo apt install wireshark-common
sudo dpkg-reconfigure wireshark-common
# Select Yes to allow non-superusers to capture packets.
sudo usermod -aG wireshark "$USER"
```

Log out and reconnect before starting the lab so its process inherits the new
group membership. Check `dumpcap -D`. The group grants local packet-capture
rights; only grant it to a trusted local user. OpenWiiM itself uses a fixed
per-run IP/port filter, non-promiscuous capture, classic PCAP format and a bounded
duration/size. It never uses sudo from the web app. If capture is requested but
cannot start, the test does not send audio.

Use the same lab start command / env as before, with `OPENWIIM_AUDIO_TESTS=1`.
For example, for an existing localhost/SSH-forwarded instance:

```bash
cd ~/openwiim-lab
OPENWIIM_AUDIO_TESTS=1 .venv/bin/python -m openwiim_lab
```

Preserve your existing port, LAN password and group-control flags if used.
The Master V2 checkout defaults to `~/openwiim-master-v2`; override with
`OPENWIIM_MASTER_V2_DIR`. The verified original A31 rootfs defaults to
`~/openwiim-lab/evidence/firmware/arylic-rootfs`; override only in local
configuration with `OPENWIIM_A31_ROOTFS`.

The previously saved `openwiim-syslog-decode-v2.py` already uses the same
repeating 10240-byte mask. Its private `--mask-out` file can be copied directly
to ignored `data/syslog-mask.bin` (mode 0600), or configured via
`OPENWIIM_SYSLOG_MASK_FILE`. No recalibration or second key format is needed.
Without the private mask, the lab still saves the original archive and
analyzes the sender/capture evidence; import plain logs separately if needed.

Select an idle registered receiver, codec, sample rate, bitrate, duration,
pair, renderer, pacing, virtual queue, sink, queue probe and diagnostic level.
The maximum volume is only a ceiling, not a requested level. Explicitly confirm
the test. The browser polls local job status; leaving the page does not stop the
run. Use **Stop active test** for cancellation. Normal app shutdown interrupts
a running test and lets the CLI clean up. One runner job is allowed at a time,
and unrelated device command operations are refused while it runs.

Each job saves files in the private ignored `data/audio-tests/<run-id>/`
folder (next to the actual database if configured differently), including the
sender JSON/log, optional PCAP, capture log, downloaded receiver archive, decoded
log if available, aggregate analysis and evidence ZIP. No automatic data
deletion. Check disk use periodically; the capture limit is about 60 MB per
run, and the ZIP duplicates the evidence on disk. A stopped/failed run can have
only partial evidence. The UI shows the last 50 run records and fixed-name
downloads; never share a raw bundle publicly without review.

For receiver diagnostics, first fingerprint the existing archive before the
test, then optionally request a new archive with the fixed local
`getsyslog` command, and re-read it after playback. An unchanged archive or
timestamps prior to the run are flagged. The current refresh command is
experimental and needs hardware validation. Pro firmware may store
`application.log` in the archive instead of `sys.log`; the analysis recognizes
both, but the newer player may expose different diagnostic markers.
A unique log session near the first captured media record with the same rate
is associated when possible; missing/ambiguous evidence is marked unverified.
This relies on the receiver/NUC clocks and does not prove actual output.

The runner does not automatically ungroup devices, change volume, invoke device
firmware updates or claim receiver audio or acoustic synchronization from sender
success. Verify the player is standalone afterwards. All channel-pair tests
remain single stereo-stream experiments until multireceiver routing and
microphone measurements are validated.


## System & updates (0.8.0)

The **System & updates** tab displays the installed Git revision and offers an
explicit check against the official `sin7ek/openwiim-lab` HTTPS main branch.
Installation is opt-in (`OPENWIIM_SELF_UPDATE=1` plus a configured password,
non-root process, and service supervisor). It uses a clean, code-only Git
fast-forward, confirms the exact fetched commit, then requests normal Uvicorn
shutdown. The browser verifies the new process identity and revision before
reloading. No root privileges or arbitrary commands are needed. Do not enable
this feature for a manually run or unsupervised process. The official upstream
maintainers are trusted to supply code. Keep the password private and restrict
access to the trusted LAN or SSH tunnel; do not expose this port to the Internet.

For the installed system `openwiim-lab.service` with an EnvironmentFile:

```bash
sudo mkdir -p /etc/systemd/system/openwiim-lab.service.d
sudo tee /etc/systemd/system/openwiim-lab.service.d/updates.conf >/dev/null <<'EOF'
[Service]
Restart=always
Environment=OPENWIIM_SELF_UPDATE=1
UMask=0077
EOF
sudo systemctl daemon-reload
sudo systemctl restart openwiim-lab
```

For a user unit use the corresponding `systemctl --user edit openwiim-lab`
and `systemctl --user restart openwiim-lab`; keep the existing authentication,
LAN binding, feature flags, DB path and capture permissions. Updates are refused
when an audio test is active, a tracked change exists, current main is not an
ancestor of fetched main, an unexpected origin is configured, or requirements
change. In those cases use the terminal to resolve the issue. No automated
pip install, forced checkout or rollback. If the restart does not succeed,
inspect `systemctl status openwiim-lab` and `journalctl -u openwiim-lab`.

**Master V2 updates (0.8.2):** The same opt-in enables a separate check and
confirmed fast-forward of the configured Master V2 checkout
(`OPENWIIM_MASTER_V2_DIR`, default `~/openwiim-master-v2`) on the fixed
`experiment/master-v2` branch. The current commit is displayed independently.
An eligible update does not restart the Lab; the next audio test launches the
new script. Stop any manually launched Master V2 runs before updating; only
Lab-managed operations are interlocked. No firmware files are flashed, and
dependency changes or diverging branches must be handled manually.

**Log viewer:** The Audio tests page can show filtered last matching lines from
completed-run `sender.log`, `capture.log`, and `receiver-decoded.log` directly.
Diagnostics supports opening a fetched/imported archive's decoded contents in
memory. The System page reads the local `data/service.log` written by the
standard module launcher (2 MiB rotation, three backups), not the system-wide
journal. The server scans at most the last 16 MiB per log and returns at most
1000 matching lines with long lines shortened; original evidence remains
available for download. Logs may contain private information. View explicitly,
use the search filter, and review/redact before sharing. No remote log export.

### Experimental 4410 marker (0.8.3)

The owner-provided Center test reports a 44,100-Hz PCM stream, a 441,000-Hz
receiver-format interpretation and 192,000-Hz DMix/renderer initialization.
The captured A31 media header has bytes `22 44 ac 00` at offsets 8–11; bytes
9–10 are the observed 16-bit little-endian 44,100 marker. A controlled candidate
experiment would replace only those two bytes with `3a 11` (4,410), keeping
1,024-frame payloads, real 44,100-Hz audio, sequence/sample positions and clock
unchanged. This is not a validated protocol specification. Do not set the
actual input sample rate to 4,410. Test only on one standalone owned device at
low level, verify PCAP and receiver logs, and reject any unsupported rate or
framing. The experimental path is implemented as an opt-in temporary sender shim. Subsequent owner captures verified the 4410 marker and receiver-reported 44100 Hz on Ultra (12 s) and Pro (30 s), with zero XRUN or sync-lost lines. Physical playback remains unverified.


### Ultra group join (0.8.1)

Ultra 5.2.836052 returns `unknown command` to the legacy join request. A [WiiM
forum discussion](https://forum.wiimhome.com/threads/joingroupmaster-api-call-has-stopped-working.10809/)
reports a working `multiroom:JoinGroup` alternative between genuine players.
Update `~/openwiim-master-v2` with `git pull --ff-only origin experiment/master-v2`,
then select Modern group join API in Audio tests. It uses only the existing
synthetic lab master UUID, not a physical player's identity. Keep the receiver
standalone, stopped, and at a comfortable low level. Capture and diag logs
remain enabled. This is a separate control-plane experiment: no PCM header,
clock, security, or codec modifications. No automatic retry or fallback.
An acknowledgement and callback/capture remain necessary before success can be
claimed. An owner-provided Ultra run subsequently confirmed modern join OK,
slave-added callback and continuous captured PCM records. Its receiver log
reported a 441000 Hz format rate, 192000 Hz renderer and repeated XRUNs.
The 0.8.2 analyzer recognizes ALSA reinitialization, so this is not mistaken
for a clean playback session. Physical output and acoustic sync remain unverified.


### Run the PCM header experiment

Update both checkouts: **System & updates → Master V2: Check/Update**, then
update the main Lab if necessary. Under Audio tests choose one owned,
standalone, stopped receiver and PCM → **Divide by 10 (4410 / 4800 marker)**.
Choose actual input 44100 or 48000 Hz and duration up to 120 seconds; the
UI sets precise absolute pacing, queue 8192, -26 dBFS and capture on.
Update Master V2 first for 48 kHz or longer than 30 seconds. Keep receiver
at a comfortable level (10% recommended for initial trials). The previous hard
35% marker ceiling is removed; the updated CLI still supports an optional
explicit --max-volume limit. No automatic volume adjustment.
Choose the already validated join mode for the receiver (Modern also worked
on the owner’s Mini with the 4410 marker). No fallback or automatic volume write.

The master interposes the common send/write functions in its temporary MIPS
executable, scoped to native TCP media port 26001 and the nominated receiver.
It validates observed framing and rewrites exactly offsets 9–10 of the
4152-byte PCM records (44 AC → 3A 11 at 44.1 kHz; 80 BB → C0 12 at 48 kHz); 56-byte metadata records, actual PCM,
timestamp fields and source firmware are untouched. Any unexpected observed
format aborts. A complete capture and matching shim record totals are required
before the Lab considers the modified marker verified. The receiver log may
report either the marker or the real input rate; correlation uses both possible
reported values but calculates timing at the actual input rate. Offline
Diagnostics can select explicit actual 44100 or 48000 Hz for these captures. Neither a
successful header check nor sender timing proves physical output or sync.
The native interposer and core were tested on host loopback for both rates.
The MIPS build and 4410 marker were verified in owner captures on Ultra and
Pro. The 4800 marker and 120-second playback require new hardware tests.


### Local player controls (0.8.5)

Enable `OPENWIIM_PLAYER_CONTROL=1` for volume/mute only (already enabled by
`OPENWIIM_GROUP_CONTROL=1`). Use the Devices page or Audio tests receiver
control: **Read volume**, then drag/release the slider or mute/unmute. Each
write is explicit, performed once, and the actual device state is read back.
The ordinary device API on a group leader may affect the group; for an
individual follower use its slider in the Group explorer, routed through the
verified leader. Stop the live topology monitor to edit controls.
No player control writes while a Master V2 experiment is active.

With group control enabled, Group explorer supports adding a standalone
registered player (choose Legacy or Modern), removing a verified member,
and ungrouping ordinary multiroom groups. Modern joins use the freshly
identified leader UUID and HTTPS; no retry or fallback is attempted.
Home-theatre roles and saved profiles are not altered by ordinary grouping.
Groups with unrecognized/inconsistent topology are deliberately refused.
Readback confirms membership on the selected leader, not acoustic sync.
These device controls are tested with simulated API responses, not every
physical model. Reference: [Arylic HTTP API](https://developer.arylic.com/httpapi/)
and [WiiM Control](https://github.com/tristanreid/wiim-control).

### Experimental Master V3 (5.1.2 routing)

Update both the main Lab and the existing `experiment/master-v2` checkout through System & updates. In Audio tests, choose distinct registered devices for FL/FR, C/LFE, SL/SR and optionally HL/HR (logical role 13), their API join mode and their PCM header. Start with two idle receivers and 16 seconds, then add pairs. The eight-channel synthetic test uses one sample timeline and one native WMRM master; no native home-theater profile is written. Each selected pair gets its own PCM payload and capture. The results compare captured PCM SHA-256 to expected bytes, capture timing for common samples, and collect optional receiver logs. Hardware behavior, playback and acoustic sync remain to be tested. Ungroup receivers manually if necessary. Only owned, standalone stopped devices are eligible. No volume write; the synthetic master advertises the lowest observed receiver volume.


### Master V4
Update both Lab main and the experimental master checkout. Audio Tests now
offers a V4 engine, eight-channel 48 kHz input from local raw/WAV/FLAC or a
named pipe, and individual gain/delay. Place files or a FIFO in the displayed
local audio-inputs directory; the service does not fetch remote media or accept
arbitrary shell commands. Use files with explicit FL FR C LFE SL SR HL HR
channel order; raw/FIFO must be S16LE. WAV/FLAC require ffmpeg/ffprobe. Sessions
remain bounded to 120 seconds. Check volume and grouping manually: a confirmed
join can replace standalone playback. PCAPs may contain the supplied audio.
V4 remains hardware-experimental; no acoustic calibration claim.

### V4.1 home-theater matrix and syslog retries (0.10.1)

Update **both** main and `experiment/master-v2` via System & updates. On Audio Tests, choose
Master V4, select the receivers and Home theater (LFE to fronts), Reference or Custom routing.
The preset uses 0.5 FL + 0.5 LFE and 0.5 FR + 0.5 LFE on the Ultra's stereo stream,
C on both Center outputs, SL/SR and HL/HR unchanged. For a mono amplifier wired to only
one RCA output, you may silence the other Center row in Custom. The receiver's own bass
management and crossover determine whether the physical sub receives these frequencies;
this is **not** a third discrete output or an automatically calibrated crossover. Positive
input gain can clip before the matrix. Check both input and output clipping counters.
The matrix supports coefficients from -1 to 1 (linear amplitude), including zero/mute.

Use an 8/16-second sequential test first. Each diagnostic PCAP is verified by full-stream
SHA-256 and independent sparse signed-sample prediction for the first eight seconds
(within 1 LSB). External media/FIFO retain exact hash verification but have no known
diagnostic waveform. Neither method measures acoustic output.

Automatic syslog collection requests archive generation once and retries downloads after
5, 10 and 20 seconds (unless refresh was disabled), validating archive integrity before
accepting the result. Inspect the attempt history and freshness in Analysis details.
After a run, select the receiver under **Receiver log retry** and click **Fetch receiver
syslog again**. Later archives remain separate, with up to three requests per receiver per
run. The original receiver evidence is not replaced; the export bundle includes later
diagnostics and their timestamps. Older runs without stored UUIDs rely on the current
registered UUID and matching original IP/name/scheme, explicitly flagged as historical.
A later archive can contain unrelated sessions or have rotated, and is not proof of
playback from this run. No listening, joining or volume commands are issued by this retry.

### Experimental V5 long-run diagnostics (0.11.0)

Update the Lab (main) and Master (`experiment/master-v2`) in System & updates before starting a test. In Audio tests, choose V5, all desired distinct pairs, 48 kHz PCM and 120 s for a smoke test, then 600/1800/3600 s. Select the home-theater matrix for LFE on the fronts and mono center. V5 only accepts generated periodic diagnostics with zero per-channel delay; V4.1 remains the reference for short external-source tests. Check volume manually. Do not update either checkout or restart the Lab during a test.

V5 uses one 8 s fixture with continuous native sample numbering, not repeated join/disconnect cycles. For a 60-minute four-peer run reserve about 6 GiB free on the NUC. Each peer capture is written locally and verified sequentially; no full-size evidence ZIP is created for V5. Use **Download compact ZIP** after the run. The summary contains sender and wire statistics, payload hashes, status and syslog-analysis results, but no raw receiver archives or PCAPs. Local IPs/device names are present. Original files remain available individually. Raw syslogs may rotate; matched log sessions and acoustic sync are not established by payload verification. The streaming verifier checks every PCM record, while cross-peer capture timestamps and candidate metadata are sampled every 64 records/buckets. A 60-second status poll records group and player status without making playback decisions. First prove a short V5 run on hardware before the hour soak. Permanent live service and receiver reconnect/recovery are subsequent milestones.

### Experimental V6 bounded live input (0.12.0)

Update the experimental Master checkout as well as Lab. Select V6 for
bounded 48 kHz eight-channel S16LE input (local raw, WAV/FLAC, named FIFO
or generated diagnostic), 8–3600 seconds in multiples of eight, matrix,
gain and delay. The eight-second circular ring is shared via validated
complete-record consumer ACKs, with backpressure and no silent fill.
The compact ZIP retains input/ring statistics, per-peer exact capture
hashes and sampled timing, while raw captures stay local. Start with a
120-second diagnostic, then a 120-second paced FIFO test using
`tools/master-v6-feed.py` in the Master checkout. External PCM verification
compares captured payload with the processed source digest, not a tone
prediction. No real-time HDMI input, adaptive clock conversion, receiver
audio/sync measurement or Android/WiiM mixed playback has been verified.


## Live input latency pilot (V7, Lab 0.13.1)

Update both Lab and the experimental master in System & updates. Select V7,
Live PCM and Automatic paced diagnostic to run a separate realtime input
process without manually starting a FIFO. Start at 120 seconds and 32
prebuffer blocks, compare 16 and 8 only after a pass. Existing V6 remains
the reference. View delivery/lead metrics and export the compact summary ZIP.

With Master V7.1, continue to 4, 2 and 1 blocks after the successful
8-block reference. Keep the virtual renderer queue at 8192 until the
shortest stable input prebuffer is found and soak-tested. Then test
4096 and 2048 independently. Queue telemetry and wire verification are
not proof of physical receiver latency. The defaults remain unchanged;
new choices require updating Master in System & updates.

To capture an eight-channel local audio source, choose ALSA (install
`alsa-utils`, inspect sources with `arecord -L`) or PipeWire (install
`pipewire-bin`, inspect local graph with `wpctl status` if available).
Explicit target only; confirm actual channel order and level before playback.
The graph may perform format conversion. There is no implicit default
microphone, indefinite mode, latency guarantee, clock correction or automatic
rejoin. The V7 engine still routes PCM to the WiiM receivers.

For separate **offline** LC3plus HR latency research:
```bash
.venv/bin/python -m openwiim_lab.lc3plus --bench-low-latency --seconds 2
```
Measures 2.5, 5 and 10 ms frame configurations, equal 160 kbit/s per mono
channel, eight independent encoder/decoder pairs, local execution times,
codec-reported algorithmic delay and decode/channel-isolation checks.
It does not measure network/DAC latency or establish codec negotiation;
the native Rust receiver implementation remains separate.


## Continuous listening rotation (V7.2 / Lab 0.13.2)

Update both Lab and Master in System & updates. Select V7 and all desired
standalone receiver pairs, PCM header 4800 (48 kHz for the verified modern
WiiM targets), 120 s, 4 input blocks and 8192 native queue frames as a
starting point for this setup. Select **Listening rotation · unity fronts,
mono center** in the matrix; zero per-channel gain/delay for the first
baseline. Choose a comfortable playback level.

- Local WAV/FLAC: place your own file in the local audio-inputs directory
  displayed in the UI, select Local WAV / FLAC, enter its basename and
  choose a test duration no longer than the file.
- Live stereo: select Live PCM / player capture. Choose rotation, then
  External FIFO, explicitly targeted ALSA/PipeWire, or Local player / radio
  (Pulse monitor). All live inputs for rotation must supply stereo 48 kHz
  signed 16-bit little-endian PCM (capture tools request this format).
- Choose Stereo between receivers (FL/FR → C mono → SL/SR → HL/HR) or
  Mono between individual channels (FL → FR → C → SL → SR → HL → HR).
  Only selected receivers participate. The slot lasts 1/2/4/8 seconds;
  the selected source's sample position continues across each handoff.
  Mono is the average of L/R. There is no separate LFE test, crossover
  change, seek, loop at EOF, fade, or network group change during handoff.
- File decoding may resample and downmix known multichannel layouts.
  Rotation applies a fixed −18 dB source trim before user DSP. Nonzero
  channel delay, custom routing and unequal receiver levels can change
  perceived overlap/gaps. All previous eight-channel input modes remain
  available with rotation Off.

For local internet-radio/player monitoring, first check on the NUC
as the same account that runs the Lab:
```bash
pactl info
pactl list sources short
```
If a PulseAudio-compatible server is running (including PipeWire-Pulse)
and `parec` is installed, an explicitly chosen `.monitor` source can be
used in the Lab. For isolation, optionally create a virtual playback sink:
```bash
pactl load-module module-null-sink sink_name=openwiim_radio rate=48000 channels=2
pactl list sinks short
pactl list sources short
```
Choose this sink in your local player's audio output settings, or move only
that application's sink input using `pactl list sink-inputs short` and
`pactl move-sink-input INDEX openwiim_radio`. Then use
`openwiim_radio.monitor` as Capture target in the Lab. This requires an
existing accessible sound server and a player on the NUC. The Lab neither
opens station URLs nor starts/stops the player's internet stream. After
the test, return the player to its prior output and unload the virtual sink
using the module ID printed by load-module, if you created it.

A user-controlled local stereo FIFO producer can instead write S16LE
to a named pipe in audio-inputs (start the writer before the join barrier).
Source EOF/stall or peer failure remains fail-closed. Local captures can
contain the audible source; only share the compact summary ZIP (no raw
capture payloads). The summary verifies emitted payload bytes, frame count
and source rotation order. It does not measure acoustic synchrony.

## Overnight buffer sweep (V7.3 / Lab 0.13.5)

See [Night soak](NIGHT_SOAK.md) for a six-hour multi-run benchmark, quiet volume limit, automatic retries, simultaneous local PCM inputs, and a compact combined report.
