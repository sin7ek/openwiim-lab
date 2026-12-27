# Group audio delay research

## Evidence

Owner's lab readings (2026-12-27), obtained with the existing pywiim client:

| Device | WMRM version | Returned leadtime |
| --- | --- | --- |
| Audio Pro A10 MkII (two units) | 4.2 | scalar `600` |
| Arylic S50 Pro+ | 4.2 | scalar `600` |
| WiiM Mini | 4.3 | object `{"status":"OK","leadtime":"800"}` |

The Audio Pro Android app's discovered command strings identify
`multiroom:ConfigGet:leadtime` and `multiroom:ConfigSet:leadtime:<value>`.
Its resources label the setting "Group Audio Delay" and describe reducing
source-to-output delay for TV or piano. The exact units, allowed values,
group leader/follower behavior, persistence, and relationship to packet
timestamps or buffering have **not** been measured. This is not a measured
speaker-specific latency correction or proof of a sync defect.

Audio Pro A10 MkII uses a different HTTPS transport (mTLS on port 4443)
than the lab's standard web HTTP transport. The optional CLI uses pywiim's
existing automatic negotiation; it is not a new TLS implementation. The web
catalog getter only works with devices supported by the current web transport.

## Read and test

From the repository root, using an existing environment with pywiim installed:

```bash
/path/to/pywiim/.venv/bin/python -m openwiim_lab.leadtime 192.168.1.50
```

No settings are changed by this command. The reader accepts the observed
scalar and object variants; unsupported or invalid responses fail explicitly.

For an isolated, idle device that has been confirmed to report 600, an
optional experimental write is:

```bash
/path/to/pywiim/.venv/bin/python -m openwiim_lab.leadtime 192.168.1.50 --set 800 --expect 600 --confirm
```

Only the two observed values (600 and 800) are allowed for writes, as a
conservative lab restriction, not a confirmed firmware range. A readback is
required; the original value can be restored by reversing the two arguments
if the new reading is verified. The CLI calls the setter once, though
pywiim's own transport retry policy may apply. It never automatically
retries or rolls back. Changing the setting might interrupt audio; no
device write should be tried during normal listening. If readback fails,
inspect the current setting before proceeding.

Next experiment: capture a baseline for working native mixed-version
groups, test a single idle device, verify readback and persistence, then
measure group startup and synchronization with a controlled test signal.
Do not infer absolute latency or inter-speaker offsets from these values
alone.
