# Transport and firmware investigation — 2026-12-26

**Follow-up (2026-12-27):** a separate native stereo sender proof achieved
actual audible MP3 playback over TCP 26001 using a private recorded control
handshake. See [native stereo and identity research](NATIVE_STEREO_RESEARCH.md)
for the newer experiment. The historical UDP/LC3plus findings below remain
valid for their tested configuration; neither implies independent heights.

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

## Session setup capture — 2026-12-26

A second capture on the local bridge contains 3,284 IPv4 packets over
43.899 s between the Ultra and a different Mini assigned role 13 (Buiten).
The raw capture remains private; only protocol observations are recorded.

| Service | Observed behavior |
|---|---|
| UDP 18004 | Leader sends clear JSON WMRM SearchGroup, version 4.3, roles [10, 3, 13] |
| TCP 18008 | Leader opens TCP and sends the same SearchGroup JSON, then closes |
| TCP 24012 | Receiver opens persistent connection, 212 matched 32-byte candidate clock exchanges |
| TCP 25012 | Receiver opens persistent connection; opaque bidirectional messages with common 8-byte prefix |
| TCP 26001 | Receiver opens three connections, no application payload observed |
| UDP 26002 | Leader sends three successive data streams, each with a distinct source port |

The SearchGroup message contains the leader ID/address and follower IDs with
a parallel channel list (not published). This is direct wire evidence of
role assignment, separate from the profile HTTP API. The receiver opens
24012 about 40 ms and 25012 about 49 ms after the announcement.

On TCP 24012 the request/response data are consistently 32 bytes. Hypothesis:
little-endian uint32 sequence at 0, uint32 kind at 4 (request 0, response 1),
uint64 receiver tick at 8 (echoed), uint64 leader tick at 16 (zero in request),
uint64 at 24 always zero in this capture. All 212 requests match responses by
sequence and echoed tick. Median request interval 205.317 ms, median capture
response-minus-request 1.173 ms (range 0.583–5.576 ms). Candidate tick increments
are consistent with nanosecond units; this does not establish absolute clock
origins, true round-trip timing, playout scheduling or acoustic latency.

TCP 25012 carries opaque data segments in both directions. The prefix repeats
across observed messages; encryption and message semantics are unverified.
The leader sends a 256-byte segment shortly before each TCP 26001 connection,
then a 248-byte segment just before the first UDP data frame. TCP 26001 has
only setup/teardown and acknowledgements in this capture. Its observed
connection initiation precedes UDP data by about 0.352 s for all three streams.

| Session (capture-relative) | First UDP data | Data frames | Sequence |
|---|---:|---:|---|
| 1 | 19.459 s | 354 | 0–353 |
| 2 | 24.860 s | 617 | 0–616 |
| 3 | 32.236 s | 1086 | 0–1085 |

All three sessions reuse sequence/tick starts; candidate tick steps remain
480. They target the **same receiver**, not three concurrent receivers.
Analyzer v0.4.4 excludes same-receiver comparisons and requires sequence/tick
alignment within a 250 ms capture-time window. This is a conservative
heuristic, not a session ID or measured delay. A reused 4-tuple is not fully
split into individual sessions; TCP is not reassembled. These limitations
must be considered when interpreting captures.

Next: capture both leader-to-receiver directions for two receivers
simultaneously with a known own test signal; compare discovery and control
timelines. No media decoding, packet injection or firmware writes are needed.

## All-channel hardware mirror and codec identification — 2026-12-26

Hardware mirroring on the owner's OpenWrt DSA bridge provided a single
Ethernet capture of Ultra-to-Center, Surround and experimental Height
traffic. The switch accepted a match-all ingress mirror with hardware
offload required; a physical NUC interface in promiscuous mode received
the frames. See the [Linux MediaTek DSA implementation discussion](https://lists.openwall.net/netdev/2020/03/06/93)
and [kernel fix](https://lkml.iu.edu/2404.1/08964.html).
Use only authorized LAN captures; enable temporarily and delete the
specific filter afterwards. Example (replace interface names for your
topology; inspect existing qdiscs first, do not overwrite existing rules):

    tc qdisc add dev SOURCE clsact
    tc filter add dev SOURCE ingress pref 49152 matchall skip_sw action mirred egress mirror dev MONITOR
    tc -s filter show dev SOURCE ingress
    tc filter del dev SOURCE ingress pref 49152

If clsact already exists, omit the first command. Require in_hw and verify
with a filtered capture on the physical monitor NIC; Linux cooked any
does not enable promiscuous mode. Avoid bridging the monitor port back into
the LAN. This is a tested approach on one switch/firmware, not universal
OpenWrt support.

The 108.53-second Ethernet capture has 43,185 packets, including 10,853
consecutive type-5 data frames per receiver with matching sequence/tick.
Surround and Height bodies are identical in all 10,853 pairs; Center
matches 2,896 and differs in 7,957. The latter is a constant body in this
capture; after 28.955 s Surround and Height vary while Center remains
constant. These are transport observations, not proof of actual speaker
output or HDMI decoding. The 18 MiB capture was analyzed with a temporary
offline size-limit override; the web application's 16 MiB limit is unchanged.

### Strong codec evidence: LC3plus High-Resolution

- Candidate 400-byte body splits into independently varying **200-byte
  mono blocks** at UDP offsets 56 and 256. In the 10,853-frame Surround
  capture, both halves match a common constant block in 2,896 frames;
  only the first matches in 5,721, only the second in 2,147, neither in 89.
  The constant body is two exact copies of the 200-byte block, each
  predominantly zero. Physical left/right ordering still needs labeled
  test-vector confirmation.
- Using the installed [Google liblc3](https://github.com/google/liblc3)
  HR API (see [header](https://android.googlesource.com/platform/external/liblc3/+/refs/heads/master/include/lc3.h)),
  encoding 480 zero-valued signed-16 samples with HR mode, 48,000 Hz,
  10,000 us and 200 output bytes creates a byte-exact match to that
  captured constant block. This is a locally generated synthetic
  reference, not a copied audio excerpt.
- Sequentially decoded each observed 200-byte half with independent
  decoder state at the same parameters. PCM was discarded in memory;
  only return status and aggregate metrics retained. All 119,896 blocks
  across five captures returned success (including 22,117 non-constant
  blocks). Ordinary LC3 and alternate HR rates/durations did not accept
  all non-constant blocks in the long capture. In particular standard
  48 kHz/10 ms LC3 accepted only 4,764 of 8,046 non-constant blocks,
  whereas HR 48 kHz/10 ms accepted all 8,046. HR 96 kHz/5 ms also matched
  the silence vector but failed on most non-constant blocks. A silence
  match alone would not have been sufficient.
- This identifies the observed media codec with strong independent
  evidence as **LC3plus HR, 48 kHz, 10 ms, 160 kb/s per mono channel,
  320 kb/s per two-channel receiver**. See [ETSI TS 103 634](https://www.etsi.org/deliver/etsi_ts/103600_103699/103634/01.06.01_60/ts_103634v010601p.pdf).
  No claim of bit-perfect decoding, native Atmos, exact acoustic latency,
  firmware-wide codec selection, or live sender interoperability.
  Codec licensing must be independently assessed before redistribution.

| Capture (sanitized label) | 200-byte blocks accepted | Non-constant accepted |
| --- | ---: | ---: |
| Surround / height | 9,486 | 4,939 |
| Single spare session | 4,114 | 1,086 |
| Dual session | 25,864 | 0 |
| Attempted all-channel capture | 15,314 | 0 |
| Hardware mirror | 65,118 | 16,092 |
| Total | 119,896 | 22,117 |

The two all-constant captures alone cannot prove audio routing; the varying
long mirror capture is the stronger evidence. No captured body, device
identifier or decoded audio is included in this repository.

Next experiment: capture the independently generated isolated-channel WAV
and 5.1 AC3 control at low volume, annotate source and actual output,
score per-half changes against each channel time window, and verify
left/right ordering. Research TCP 25012 message semantics separately.
Build only an offline synthetic LC3plus HR encoder/decoder roundtrip
before attempting a live sender. Keep DLNA DMR discovery and per-receiver
playback as a parallel OpenSurround research track, with independent
acoustic sync validation.
