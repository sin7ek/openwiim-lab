# Legacy LinkPlay master interoperability — 2026-12-27

An owner-authorized Arylic master was grouped with the same spare WiiM
Mini receiver (WMRM 4.3/subversion 7) using normal hardware operation.
The receiver API reported grouped state, the Arylic master IP and
its matching master UUID. No native software master, replay,
firmware modification or audio playback was attempted in this capture.
The receiver had roamed to another AP; capture was made on that
AP's 2.4 GHz interface. The original 60,340-byte PCAP stays private.

## Transport

The 45.874-second capture contains 560 IPv4/Ethernet capture packets
and two SYN-anchored sessions each on TCP 24012 and 25012.
No 26001/26002 media observed; the host-pair capture filter also
does not establish the absence of broadcast announcements.

| Clock flow | Matched request/response | Median capture response time |
| --- | ---: | ---: |
| 1 | 91 | 0.413 ms |
| 2 | 82 | 0.4105 ms |

The 32-byte clock request and response framing/sequence echo matches
the prior clock hypothesis. Capture response times are not receiver
playback latency, clock accuracy or acoustic alignment.

## Control framing

The first receiver/master candidate marker need not be shared. The
Arylic master begins with a different eight-byte candidate marker from
all tested WiiM Pro/Ultra references, while the Mini receiver marker
matches the existing Mini captures. The within-direction marker recurs
at eight-byte aligned offsets.

| Direction | Session | Marker offsets | Bounded candidate lengths | Unbounded tail |
| --- | --- | --- | --- | ---: |
| Receiver | 1 | 0, 440, 544 | 440, 104 | 168 |
| Master | 1 | 0, 432, 688, 872, 1064 | 432, 256, 184, 192 | 184 |
| Receiver | 2 | 0 | none | 440 |
| Master | 2 | 0, 432, 688 | 432, 256 | 184 |

Both TCP sessions are bidirectionally SYN-anchored, no reassembly
gaps or conflicting overlaps. The first 440 receiver bytes are identical
across the two sessions. The master has 872 identical initial stream
bytes across both (first 432-byte candidate, second 256-byte candidate,
then 184 bytes). Session 2's last 184 bytes are not independently
marker-bounded; the repeated prefix alone is not a decoded record length.
Session 1 has a TCP reset and a FIN in one direction; the reason is not
established.

### WiiM comparison

| Comparison | RX first 440 bytes equal aligned blocks | RX differing block offsets | TX1 candidate lengths | TX common prefix |
| --- | ---: | --- | --- | ---: |
| Arylic session 1 vs 2 | 55/55 | none | 432/432 | 432 |
| Arylic vs each of nine controlled newer Pro name captures | 38/55 | 304–432, step 8 | 432/440 | 0 |
| Arylic vs historical Ultra theater sessions (three captures) | 54/55 | 304 only | 432/440 | 0 |

All cross-family RX comparisons share exactly the first 304 bytes.
In the first master candidate body (offset >=32), one distinct aligned
8-byte block occurs in both Arylic and controlled Pro, at different
offsets; two distinct blocks recur in Arylic and an older Ultra theater
candidate. This is compatible with some common encoded/serialized
material, not evidence of equal plaintext or a common key.

No selected known display-name, identifier or group-command strings were
found in the first Arylic master candidate in ASCII or UTF-16 variants;
empirical entropy after the initial 32 bytes is 7.3756 bits/byte.
Multiple recurring aligned blocks also occur between different Arylic
master records. For example, TX1 and TX2 share seven distinct aligned
8-byte body blocks and have a 40-byte common prefix. This does not
establish encryption or a plaintext encoding, but the hoped-for
straightforward readable handshake has not been observed.

## Analyzer update

`handshake_trace` previously required equal initial 32 bytes in both
directions. The opt-in independent-marker mode derives markers
separately, compares observed receiver windows and marker-bounded
first master candidates (including different lengths). The default
shared-prefix behavior is unchanged. No raw bytes or fingerprints
are exported; the final tail is never assumed complete.

```bash
python3 -m openwiim_lab.handshake_trace --independent-markers \
  evidence/legacy-master/arylic-mini.pcap \
  evidence/handshake-matrix/A1.pcap
```

Two synthetic tests added; all 76 Python tests and existing JS
smoke test passed. The private legacy, controlled Pro and historical
Ultra captures were analyzed locally.

## Next discriminating experiment

Capture a normal hardware A/B/A comparison with the same Arylic and
Mini, only changing the master's display name by one character at
constant length, then restoring the original name. Record the
Arylic firmware/WMRM metadata using the supported HTTP status API
if available (modern HTTPS failed on this device). Verify actual
master UUID/IP, same receiver BSSID and standalone state between
runs. This directly compares the older master name-sensitive regions
with the existing Pro results. No replay or speculative live mutation.
The legacy master route establishes interoperability but not an
independent software identity or a simpler readable handshake.


## Confirmed legacy device metadata

Read-only local HTTP getStatusEx confirms Arylic S50A (project ARYLIC_S50A),
hardware A31, firmware 4.6.415145, release 2022-04-27, branch
A31_stable_4.6 and WMRM 4.2. The receiver reports WMRM 4.3/subversion 7.
The observed normal group therefore verifies at least this particular
cross-version master/receiver control pairing, not general compatibility
or media playback. The legacy unit accepts the HTTP status API; its
HTTPS handshake failed in the prior probe. The reported security
version 2.0 and Wi-Fi authentication/encryption fields are separate
metadata and do not identify the TCP 25012 control encoding.
No identifiers, addresses or device-specific secrets published.

## Firmware follow-up

Owner-supplied matching-version A31 archive contains native WMRM code.
Static TCP SendMsg/RecvMsg wrapper call references establish Triple DES
ECB in the legacy command layer. See [A31 firmware research](A31_FIRMWARE_RESEARCH.md)
for evidence and limitations; the capture itself remains undecoded.
