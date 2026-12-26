# Transport and firmware investigation — 2026-12-26

## Physical setup and result

Ultra leader (Linkplay.5.2.836052), Pro surround receiver
(Linkplay.4.8.833748), Mini experimental height receiver
(Linkplay.4.6.833047). Center Pro is not included in this capture.
Role 13 is accepted as active group metadata; role 10 is the surround pair.

A 6,000-packet Ethernet capture on the local bridge, filtered to leader
traffic to the two receivers on UDP destination port 26002, was analyzed
offline. Original PCAP remains private. The source ports differed.

| Metric | Pro surround | Mini height |
|---|---:|---:|
| 456-byte UDP payloads | 2372 | 2371 |
| 56-byte UDP payloads | 584 | 673 |
| Candidate sequence range | 3612–5983 | 3612–5982 |
| Candidate sample tick stride | 480 | 480 |
| Approximate frame rate | 100/s | 100/s |
| Approximate 400-byte body bitrate | 320 kb/s | 320 kb/s |

Matched by both candidate sequence and timestamp: 2,371 pairs. 2,006
complete UDP payloads were identical; **2,371 of 2,371 bodies after offset
56 were byte-identical**. The one unmatched sequence lies at the capture
boundary. Median capture arrival difference (Pro minus Mini) was 0.005 ms,
not acoustic delay. Mean intervals were approximately 10 ms; median
intervals about 2.12 ms, indicating bursty capture arrivals. The source clock
stride is consistent with 48 kHz at 100 frames/s, not proof of codec or rate.

Repeated physical listening on TCL/Plex with a 7.1.4 EAC3+Atmos channel test
showed simultaneous surround and top output on each side under both Auto
and passthrough TV settings. Plex direct play describes server-to-client
delivery; the HDMI audio format was not captured. WiiM Home displayed AC3.
The evidence supports duplicate transport bodies on these two receivers in
this configuration, not independent height output or certified Atmos support.

## Observed framing hypothesis (UDP payload offsets)

| Offset | Size | Observation |
|---:|---:|---|
| 0 | 4 | Magic 98 ba dc fe |
| 4 | 2 | Little-endian payload length (56 or 456) |
| 6 | 2 | Little-endian type (0 or 5) |
| 8 | 4 | Unknown |
| 12 | 4 | Candidate LE sequence number in type 5 |
| 16 | 8 | Candidate LE sample timestamp in type 5 |
| 24 | 32 | Unknown header semantics |
| 56 | 400 | Candidate data body in type 5 |

Not a protocol specification. No codec identification, decoding, encryption
claim or sender implementation. No packet replay. Small packets need further
analysis. Candidate bitrate excludes headers and control traffic. No claim
of measured acoustic synchronization.

## Firmware metadata

The fixed read-only getters `getMvRemoteUpdateDeviceOtaInfo` and
`getMvRemoteUpdateStatus` responded on the tested hardware; Ultra status
returned 20 while the app reported no new update. Code semantics are not
established. Image metadata:

| Player | Images |
|---|---|
| Ultra | hdmi 1100, moduleMulti Linkplay.5.2.836052 |
| Pro | mcu 0, gc4a_zip Linkplay.4.8.833748 |
| Mini | moduleMulti Linkplay.4.6.833047 |

The observed OTA hostname wiimhome-ota-gva.linkplay.com resolved via an EU
service hostname. TLS prevents inferring a firmware download URL from this
capture. No firmware binary obtained; no update started. Export excludes
project/device identifiers, MACs and serials.

## Next controlled experiment

Capture a fresh activation and teardown on the owner's bridge with all
leader-to-spare receiver traffic (including TCP and reverse UDP), then
capture steady playback. Start with existing verified profiles, not new
writes. Consider a mirrored switch port for traffic not visible on the
bridge. Compare a known stereo test signal, regular theater and role-13
topology; note exact source format and timestamps. Keep captures private.
Use known test signals to validate independent output and measure acoustic
timing before attempting any isolated OpenSurround sender. Session setup,
clock mapping, codec and receiver routing still need evidence.

The analyzer uses standard-library parsing, accepts classic Ethernet PCAP,
and does not retain or export media bodies. PCAPNG can be converted locally
with `editcap -F pcap input.pcapng output.pcap`.
