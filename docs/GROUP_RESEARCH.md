# WiiM group research

## Observed active state

Read the group leader via `multiroom:getSlaveList` (HTTPS or HTTP as supported).
On a WiiM Ultra (firmware branch 5.2, Linkplay multiroom 4.3) with two WiiM Pro
followers, controlled comparisons showed these values:

| Active configuration | group_type | slaves | Center channel / group_channel | Surround channel / group_channel |
|---|---:|---:|---|---|
| Ungrouped | -1 | 0 | absent | absent |
| Regular multiroom | 0 | 2 | 0 / -1 | 0 / -1 |
| Home Theater | 3 | 2 | 3 / 3 | 0 / 10 |

The Home Theater `group_channel` values describe the observed center and
surround pair in this setup. Do not assume all firmware or other speaker
configurations use identical mappings. A follower's own `getStatusEx` reported
`group: "1"`, `master_ip`, and `master_uuid` in both group modes; the center's
`getPlayerStatus` and `getPlayerStatusEx` both reported `ch: "3"` in theater
mode. Those facts alone do not provide a writable API.

The `surround` field changed from 0 to 1 in an ungrouped-to-theater test, but did
not change in the regular-multiroom-to-theater comparison. Its full meaning is
unresolved; **do not use it as the sole theater detector**. An initially
configured TV-input group returned zero active followers in one snapshot.
A separate Spotify test confirmed actual multiroom (type 0) and its transition
to theater (type 3). The cause of the earlier discrepancy is not established.

Group Explorer distinguishes actual reported topology from saved profiles and
unknown or unavailable results. It retains raw numbers rather than guessing
roles for unknown values. A follower's reported leader is shown, but not
contacted automatically. Counts and partial responses are reported with warnings.

## Additional read-only lead

The community [WiiM HTTP API multiroom reference](https://cvdlinden.github.io/wiim-httpapi/tags/Multiroom.html)
lists `multiroom:getnamegrouplist`, which may return `grouplist` and
`current_group_id`. [Community stereo-pair observations](https://forum.wiimhome.com/threads/beta-test-stereo-pair.9475/page-6)
show richer saved records, including group types, names, IDs and follower
channel assignments. This is a separate namespace from actual live topology
and the reader has since been tested on hardware. Existing saved-profile activation is now hardware verified in both directions; see [APK research](APK_RESEARCH.md).

The [Linkplay WiiM SDK](https://github.com/Linkplay2020/wiim) exposes local
UPnP and HTTP control and generic multiroom operations. That is not evidence
of a supported Home Theater setter. Public sources reviewed have not
established the app's Home Theater creation or role-assignment request.

## Next controlled research session

1. Set playback to a comfortable volume. Register/select the leader in Group
   Explorer and enable saved profiles.
2. Start the live monitor and label the baseline with a marker.
3. In WiiM Home, make one change: activate a regular group, then mark the
   action and wait for the state change in the monitor.
4. Switch to Home Theater, mark the action, wait for the next event.
5. If possible, leave the group, then reactivate the same saved profile;
   compare the reported current group ID and saved profile records.
6. Stop and download monitor JSON; download the latest topology if useful.
7. Inspect UPnP service descriptions for relevant read-only schemas.
   A service action name alone does not establish a safe write operation.

Use one change per experiment to avoid attribution errors. The monitor polls
only the selected device, so events may be delayed by a few seconds and
intermediate states may be missed. Its log lives in the current browser
page (up to 200 events), not in the database; export it before navigating
away or refreshing. A timestamped marker is a human annotation, not proof
of the timing of an individual network request.

## Authorized app traffic (next step, not implemented in the lab)

To find the writer, correlate monitor markers with an authorized capture of
your own WiiM Home app's network traffic. An Android local VPN capture tool
(e.g. PCAPdroid, scoped to WiiM Home) can identify connection endpoints and
protocols; an AP/router capture is useful only if the traffic traverses that
capture point. Switched LAN traffic and hardware-offloaded traffic may not
be visible from the lab host or router. Capture only the app/devices
involved, not unrelated household traffic. Do not upload unredacted capture
files or credentials to public repositories.

TLS generally hides request paths and bodies from ordinary packet captures.
A capture alone may only establish peers, ports, and timing. Do not disable
device security or assume decryptability. First inspect cleartext UPnP
schemas, saved group profile reads, and public SDK code. Do not guess or
batch potentially state-changing commands. The experimental console requires explicit opt-in; verified saved-profile activation is available separately in Group Control.

## Upstream handoff

The numeric fixture and mode/role observations above are sanitized: no
household addresses, UUIDs, names, track metadata, or raw captures are
included. Tests reproduce the observed numeric shape using synthetic
identities. Before an upstream contribution, validate the new control wrapper on hardware and report firmware-specific results with
all private values removed. No upstream change has been submitted.
