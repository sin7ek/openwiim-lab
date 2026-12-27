# Native stereo sender and master identity research — 2026-12-27

Status: physical proof of concept on an authorized, isolated LAN. This is
a research milestone, **not an integrated OpenWiiM Lab sender**, release,
firmware modification, or evidence of independent Home Theater heights.

This document publishes independently observed protocol behavior and aggregate
results. Original PCAPs, replay records, private device identities, local
addresses, APK binaries and logs remain in the owner's private evidence store.
No captured media or control payloads are distributed here.

## 1. Test environment and evidence levels

A Debian NUC acted as software master; a WiiM Mini (Linkplay.4.6.833047,
WMRM 4.3/subversion 7) acted as the spare receiver. A WiiM Pro
(Linkplay.4.8.833748, WMRM 4.3/subversion 7) supplied an earlier reference
control session. The reference master was isolated during NUC replay.
The Ultra supplied a second independent reference capture.

Before live replay, the private experiment verified receiver identity,
standalone/stopped state, low volume (0–10%, tested at 5%), mute state and
reference-master API unreachability. Network isolation including alternative
interfaces was required separately. Reference replay is limited to the
recorded receiver and expected initial signature. No firmware or persistent
configuration write was requested; grouping changes nevertheless persisted
after a transport disconnect. Do not equate transport closure with ungrouping.

Evidence labels: **audibly confirmed** = operator heard expected content;
**wire/API verified** = measured transport or status; **offline verified** =
local decode/analysis; **hypothesis** = not yet demonstrated.

## 2. First native stereo playback

| Experiment | Observation | Result |
| --- | --- | --- |
| M1 synthetic tone | Repeated 500 Hz tone heard from spare Mini | Audibly confirmed |
| M2 stereo pattern | 440 Hz left, 880 Hz right, both, then silence; repeated three times | Practical listening pass; separation/crosstalk not instrumentally measured |
| M3 local file playback | Recognizable stereo music from local FLAC transcoded to MP3 | Audibly confirmed |

M1 used 12 seconds of 44.1 kHz signed 16-bit stereo PCM: one second silence,
ten seconds 500 Hz tone, one second silence. The confirmed tone used
amplitude 2000 (approximately -24.3 dBFS peak). M2 used 8000 for increased
audibility. The receiver's low line output and volume explain the weak
listening level plausibly, not a measured acoustic attenuation.

The source is encoded with libmp3lame as MPEG-1 Layer III, 44.1 kHz, stereo,
320 kb/s CBR, joint stereo disabled; Xing/ID3 tags disabled. The offline
validator requires channel mode 0. Omitting `-joint_stereo 0` produced a
local frame-validation error at byte zero, before any network session.
This does **not** establish that the receiver rejects joint stereo.

Verified offline and on the wire for the 12-second tone:

| Metric | Value |
| --- | ---: |
| MP3 frames | 461 / 461 transmitted |
| Encoded duration | 12.042 s |
| MP3 payload bytes | 481,698 |
| TCP connections | 24012, 25012, 26001 |
| Clock replies in successful runs | 108–110 |
| Received control bytes | 536 |
| Initial control signature | Repeated exact match |

Connection establishment order varied between 24012 and 25012 without an
observed playback failure. File playback proves arbitrary source content
can be transcoded to this transport; it does not prove native FLAC, lossless
PCM, gapless or sustained realtime streaming. Only one receiver has been
driven in the software-master playback proof.

## 3. Transport paths (distinct from the earlier LC3plus experiment)

| Service | Evidence in native stereo proof |
| --- | --- |
| HTTPS device API | JoinGroupMaster forms group and registers NUC address |
| UDP 18004 + TCP 18008 | SearchGroup combination forms group; either alone not tested |
| TCP 24012 | Receiver-initiated clock exchanges |
| TCP 25012 | Receiver-initiated opaque control exchange |
| TCP 26001 | Receiver-initiated native MP3 data connection |

Normal grouping was initiated either using the device's JoinGroupMaster API
or an observed WMRM SearchGroup announcement. Both led to the same initial
440-byte incoming control signature. SearchGroup announces a master UUID but
this alone did not set the receiver's reported master UUID.

The reference stereo control sequence consisted of four initial records
(440, 240, 384, 168 bytes) and a later 240-byte playback record. Their meaning
is not fully established. The receiver initiated the audio connection
after the later playback phase during the verified reference replay.
No raw records are included in the repository.

Candidate MP3 data framing: 56-byte header, magic 98 ba dc fe, type 1,
format bytes 22 44 ac 00, sequence and sample-position fields; 1044/1045
byte MP3 frames result in 1100/1101 byte application records. The candidate
header structure is little-endian `<4sHH4sIQQQIIQ`; further timing fields
remain provisional. Frame sample count 1152, interval approximately
26.122 ms at 44.1 kHz. Offline framing/decode passed.

The 32-byte clock request/reply structure is consistent with
`<IIQQQ`: sequence, kind, echoed receiver tick, candidate master tick,
trailing field. The experimental sender responded using its monotonic
nanosecond clock. The actual clock origin, playout mapping and drift
correction are not established. The short probe used burst delivery at
approximately twice nominal frame rate and a candidate presentation offset;
this is not a continuous realtime streaming engine or validation of sync.

The earlier [LC3plus HR/UDP research](TRANSPORT_RESEARCH.md) remains
independent evidence for 48 kHz/10 ms, two 200-byte blocks over UDP 26002
in the tested Home Theater configuration. That mode has strong offline
codec identification but no demonstrated native LC3plus sender playback.
Do not conflate stereo TCP MP3 with theater UDP LC3plus.

## 4. Master identity isolation (M4a)

An explicit ungroup operation preceded each probe. The receiver's status
reported a software-master IP and the reference Pro's real UUID during
successful replay. After the reference Pro reappeared on the network,
receiver and Pro automatically formed a group again with the real Pro IP
and same UUID. This is an observed outcome, not a validated general
handover or automatic restoration feature.

| Probe | Group | Master address | Master UUID |
| --- | --- | --- | --- |
| Before join | Standalone | Absent | Absent |
| Join API only; no replay | Grouped | NUC | Empty |
| SearchGroup only; no replay | Grouped | NUC | Empty |
| Join + first outbound 440-byte reference record only | Grouped | NUC | Reference Pro |
| First-record probe after disconnect | Grouped | NUC | Reference Pro |
| Full reference replay and playback | Grouped | NUC | Reference Pro |

The no-replay join probe received 440 control bytes and returned 69 clock
responses; the SearchGroup probe returned 70. The first-record-only probe
returned 72, transmitted exactly one 440-byte control record and no audio.
The master UUID persisted during and after that probe. An asynchronous
after-join query in the prefix probe occurred after the record send; the
separate no-replay baseline is therefore essential to causal interpretation.

**Result:** the first outbound control record is sufficient in this test
context to register the reference identity. The later three initial records
and playback record are not necessary for this result. This does not yet
identify the byte field or establish how to generate a valid independent
master identity. Replaying a captured identity is not a generic master
implementation.

## 5. Control-record differential analysis (M4b)

| Record | Length | 8-byte blocks |
| --- | ---: | ---: |
| Receiver initial record | 440 | 55 |
| Master initial record 1 | 440 | 55 |
| Master initial record 2 | 240 | 30 |
| Master initial record 3 | 384 | 48 |
| Master initial record 4 | 168 | 21 |
| Playback record | 240 | 30 |

All six share the first 32 bytes and aligned eight-byte blocks at offsets
40, 48, 56, 64 and 72. Offset 80 matches in five of six. Incoming and
reference outgoing 440-byte records share an 88-byte prefix. Identical
eight-byte blocks also appear at different offsets across records
(e.g. 224/168/112). Complete UUIDs were not found in plain ASCII or as
the raw binary sequence. These are structural observations, not a cipher
identification.

The 240-byte initial record 2 and later playback record share 27 of 30
aligned eight-byte blocks. Only offsets 120, 152 and 160 differ. This is
useful differential evidence; individual field meanings remain unknown.

Existing captures from the Pro and Ultra to the **same Mini receiver** were
reanalyzed offline. Both contained an identical first incoming 440-byte
receiver record. The first outgoing master records share the first 112
bytes (14 of 55 blocks); remaining 41 aligned blocks differ. The Ultra's
first outgoing record was identical in two separate captured sessions.
The comparison uses contiguous TCP bytes from the observed direction,
not arbitrary individual TCP segment lengths. Other captures contained
different lengths/configurations or possibly began mid-session; they
were not treated as equivalent records.

A deterministic eight-byte block encoding or 64-bit cipher is a hypothesis.
ECB-like behavior is compatible with repeated blocks at varying offsets,
but the algorithm, mode, framing and any authentication remain unproven.
Do not attempt speculative live byte changes.

## 6. APK and firmware investigation

The previously supplied WiiM Home 3.6.15.261208 XAPK was reopened for
static analysis (base APK with four DEX files and ARM64 split).
The app contains master UUID/WMRM metadata and a JoinGroupMaster literal.
String references to DES/ECB/NoPadding, Blowfish and DESede are present.
A targeted DEX scan identified a DES reference near jCIFS/SMB-related
crypto calls; this may implement NAS access rather than WMRM. General
Bouncy Castle/Conscrypt references are not WMRM evidence either.
A targeted string search of libwiimundk.so yielded no direct matches for
the investigated WMRM service names/ports/cipher names; absence of strings
is not absence of functionality. The static scan is not a complete callgraph.

It is plausible that the device firmware/SDK performs master-to-follower
negotiation while the app only requests grouping. Investigate legally
available documentation/firmware and do not publish proprietary code,
device-specific replay blobs or credentials. See [APK research](APK_RESEARCH.md).

## 7. Next work and acceptance criteria

- Preserve the private known-good tone, stereo and local-file baselines,
  logs and hashes; keep actual controls out of the default read-only Lab.
- Reassemble TCP streams with session boundaries, direction, retransmission
  handling and record framing; compare repeat captures and controlled
  configuration changes. Distinguish application record length from TCP
  segment length. A third reference master can be captured with the same
  isolated receiver/configuration if existing evidence is insufficient.
- Establish record semantics and an independent identity without a
  real master's replay identity. Verify identity before/after disconnect
  and explicit ungroup; measure and document safe cleanup.
- Dual receiver: independently identifiable stereo test signals at low
  volume, with each receiver verified by identity and actual output. This
  is distinct from ordinary same-content multiroom grouping.
- Streaming engine: bounded buffering/backpressure, duration beyond
  12 seconds, end-of-stream, reconnect and clock/presentation timing
  measurements. Measure relative acoustic or electrical latency and drift;
  clock reply count does not prove sample alignment.
- Investigate native lossless or other supported media modes separately.
  Validate codec licensing before distributing a live codec/backend.
- OpenSurround integration: route decoded channels, DSP, level matching
  and clock correction to independently verified nodes. 5.1.2 and 7.2.4
  remain software architecture goals, not WiiM firmware features.

Private evidence includes the original Pro-reference experiment, louder tone,
stereo and local file variants, no-replay identity probes, one-record prefix
probe, receiver control capture, and original PCAPs. Their exact local
paths, hashes, device identifiers, replay data and test commands are
retained in a private research handoff, not in this public repository.
No live code or new public API is shipped by this documentation update.

## 8. Reassembled control trace follow-up — 2026-12-27

A new standalone module (`python -m openwiim_lab.control_trace`) reuses the
bounded classic Ethernet PCAP parser. It separates reused TCP tuples when
a new receiver SYN is observed, handles sequence wrap, orders segments,
deduplicates consistent overlaps, detects conflicting bytes, and never
fills gaps. A missing SYN is explicitly labeled. It compares contiguous
440-byte candidate windows without disclosing raw bytes, addresses,
fingerprints or input filenames. A candidate window is not a decoded
application record. The existing web analyzer remains unchanged.

Seven original private captures were analyzed (11 observed TCP 25012
sessions). The two stereo reference windows have captured SYNs in both
directions, zero gaps and no overlaps. The Pro and Ultra receiver windows
are identical; master windows share precisely the first 112 bytes (14/55
aligned blocks), independently reproducing the earlier comparison.
An additional master-only Ultra capture has a SYN-anchored outgoing
window identical to the bidirectional stereo Ultra capture; the receiver
window is unavailable, so no receiver identity comparison is implied.

### New evidence: offset 304 in three same-master theater sessions

Three previously collected owner captures (single spare, dual session,
all-channel attempt) include receiver SYNs and both directions, with the
same Ultra-to-spare receiver association. Their contemporaneous
SearchGroup announcements each report the same ordered role list
[10, 3, 13]. One duplicate 440-byte receiver segment in the dual capture
is deduplicated without a conflicting overlap. All three comparison
windows have no gaps.

| Pair | Initial receiver window | Initial master window |
| --- | --- | --- |
| Single spare vs dual | 55/55 equal blocks | 54/55 equal blocks |
| Single spare vs all-channel attempt | 54/55 equal blocks | 54/55 equal blocks |
| Dual vs all-channel attempt | 54/55 equal blocks | 54/55 equal blocks |

Every differing block in these six directions is at **byte offset 304**
(the 39th eight-byte block; bytes 304–311 inclusive, zero-based).
All other bytes in each corresponding direction's first 440-byte
window agree. The first pair has an entirely identical receiver window
yet the master changes that block. The third capture changes the same
block in both directions. This makes the offset a focused candidate for
a changing field, not evidence that it is the UUID, role, nonce, clock
or other specific semantic. Identical role arrays make a simple
role-list explanation insufficient. The theater-mode windows must not
be conflated with the stereo-mode Pro/Ultra comparison.

Next: controlled repeated same-master, same-receiver, same-profile
captures while idle, then change one benign user-controlled setting at a
time. Compare timestamp context and this block; retain full reference
control records privately. No speculative field mutation or live replay
required.

Validation: seven new synthetic unit tests (wraparound, out-of-order
and overlapping data, gaps/conflicts, mid-capture input, tuple reuse,
redaction, near-match reporting and input bounds); 47 total Python tests
passed, plus existing Node mock-DOM smoke test. The tool ran successfully
on all seven original PCAPs offline. No hardware commands were issued.

## 9. SDK / Spotify Connect follow-up

Saved experimental profiles have been observed in the real WiiM Spotify
Connect device picker. A local read-only ZeroConf getInfo query to the
Ultra's mDNS-advertised endpoint confirmed one standalone alias and six
saved-group aliases, including the three Lab-created experimental profiles.
All six group alias names match the saved profile API (four type 3,
two type 0). Direct identifier equality was not demonstrated. A later API monitor
confirmed two role-13 additions during device-reported Spotify playback,
with saved profile changes and one asynchronous topology transition.
The operator confirmed switching exclusively in Spotify without WiiM
Home. Exact picker action timings and independent height playback remain
unverified. Historical Linkplay A31 documentation references
SDK offerings; a public current native WMRM transport SDK was not located.
See [SDK research](SDK_RESEARCH.md) for sources, sanitized results and the next correlation test.


## 10. Candidate control message framing — 2026-12-27

New offline CLI: `python -m openwiim_lab.handshake_trace <private-pcap-files>`.
It reuses the bounded TCP reassembly but examines the entire contiguous
prefix instead of just the first 440 bytes. It requires both SYNs,
conflict-free prefixes of at least 440 bytes, and an identical initial
32-byte prefix. It derives a candidate eight-byte marker from the
session itself, searches all offsets and reports only aligned occurrences,
sizes and relative differing-block offsets. The final unbounded tail is
never counted as a complete candidate record. This is not a decoder.

Of 11 sessions in seven original private captures, five met those
conditions. All five shared exactly one initial eight-byte marker and
one initial 32-byte prefix. All ten eligible directions had the next
marker at offset 440. The eight-byte marker also occurs at boundaries
where the 32-byte prefix does not, including the 96-byte receiver
responses. Candidate lengths were derived from the distance between
markers in reassembled bytes, not TCP segment lengths.

| Capture family (eligible sessions) | First master candidate sizes | First receiver candidate sizes |
| --- | --- | --- |
| Pro stereo (1) | 440, 240, 384, 168, 240 | 440, 96 |
| Ultra stereo (1) | 440, 256, 384, 168 | 440, 96, 96 |
| Ultra theater (3) | 440, 256, 792, 168 | 440, 96, 96 |

The Pro's second and fifth master candidates (both 240 bytes) differ
only at aligned offsets 120, 152 and 160, independently reproducing the
known playback-record comparison. The common initial 32-byte prefix
does not occur at every candidate boundary. Marker recurrence is useful
framing evidence, not proof of a protocol delimiter; an internal
occurrence could be a false boundary. Neither message type nor length
encoding, encryption, field semantics or independent identity generation
has been established. A successful sender must not be built by assuming
these hypotheses are valid.

### Controlled next capture matrix

Use the owner's existing authorized port mirror, a single spare receiver,
real reference masters and the normal WiiM app. Start capture before
grouping; ensure the receiver starts standalone, keep playback stopped
and volume low. Capture only TCP 25012 between the chosen pair. Repeat
identical Pro-to-Mini joins twice (A1/A2); then, if convenient, change only
the Pro's display name temporarily using its normal UI, make a third
capture (B), and restore the original name. Keep the receiver, firmware,
mode, source and other settings constant. If practical, repeat once after
restoring the name (A3). Compare actual topology readback and both TCP
directions. A second real master with the same receiver/configuration
is a separate identity contrast, not equivalent to a rename. A rename
does not change hardware identity and may not alter the WMRM bytes.

Examples (substitute local private capture paths):
```sh
python3 -m openwiim_lab.control_trace A1.pcap A2.pcap B.pcap A3.pcap
python3 -m openwiim_lab.handshake_trace A1.pcap A2.pcap B.pcap A3.pcap
```

Record whether the initial 440-byte identity-bearing window and offset
304 remain stable, change only for B, or vary across identical joins.
No speculative live field writes, identity replay or audio required.
Do not place raw captures, IDs, replay bytes or local filenames in Git.
The new tool's tests cover candidate intervals across TCP segmentation,
short-prefix markers, missing SYNs, mismatched shared prefix, unaligned
occurrence, tail handling, marker bounds and gaps. All 52 Python tests
and existing JS mock-DOM smoke test pass; seven private PCAPs processed
offline. No device commands were issued by this implementation.


### Controlled A1/A2 same-master baseline

The owner restored authorized bidirectional hardware mirroring on the
bridge's Pro-facing port to the NUC monitor port; both ingress and
egress filters reported hardware offload. Two fresh, idle Pro-to-Mini
joins produced one bidirectional SYN-anchored TCP 25012 session each.
Both had zero gaps, zero overlap and zero conflicting bytes. The entire
initial 440-byte receiver windows are identical, and all 440 bytes
(55/55 aligned blocks) of the master windows are identical. In particular
offset 304 did not change. Both received 608 contiguous application bytes;
master prefixes were 1912 and 2080 bytes, with the latter containing
one additional 168-byte TCP payload segment. A2's candidate framing
begins 440, 240, 384, 168; neither test used playback. Both sessions
eventually observed TCP reset; A2 also observed one FIN direction.
This establishes deterministic initial windows across these two
controlled joins, not the absence of authentication, challenge or nonce
elsewhere in the protocol, or a decoded master identity.

Next: temporarily change the master display name by one character while
keeping its length unchanged, capture B, then restore and capture A3.
Compare both directions and all initial windows, regardless of whether
receiver windows remain equal. No live control mutation is required.


### Controlled A/B/A display-name contrast — name-sensitive block at offset 112

The owner returned the comparison output for the planned four captures
(A1, A2, B, A3; the single-character equal-length display-name change
and restoration). The three baseline/restored master windows are all
identical. The B master window differs from A2 and A3 at exactly one
aligned eight-byte block: offset **112** (bytes 112–119, zero-based).
Both comparisons have identical receiver windows, 112 identical leading
bytes, and 54/55 equal aligned blocks. Both directions are SYN-anchored.
Offset 304 remains identical in this contrast. This is strong causal
evidence for a display-name-sensitive field at offset 112, **not** a
decoded plaintext field, UUID location, or proof of a specific cipher.
A prior stereo Pro/Ultra comparison also first diverged at offset 112;
that observation alone cannot distinguish the other fields.

Next: if appropriate, use a one-character change at the beginning of
the original name (same length), then a longer name crossing an
eight-character boundary and restore. Compare both directions, candidate
record lengths, and all differing offsets. Variable-length encoding,
prefix bytes, terminators, metadata fields and independent transforms
remain possible. Verify actual reported display name before each capture.
No raw records, speculative live writes or replay changes were made.


### Name position/length contrast — change propagation at offset 120

The owner supplied the redacted five-capture comparison report in the
planned A1/B/C/D/E order (baseline six characters, last-character and
first-character six-character contrasts, then eight and nine characters).
The pasted report omits its final outer closing brace, but includes all
ten pair comparisons and all five session summaries. All five sessions
had bidirectional SYNs, zero gaps, zero overlap, and equal initial
receiver windows. Each direction includes a 440-byte TCP payload
segment; all first master windows are 440 bytes.

| Pair | Equal aligned blocks | Common prefix | Different offsets |
| --- | ---: | ---: | --- |
| A1/B, A1/C, B/C | 54/55 | 112 | 112 only |
| A1/D, A1/E, D/E | 15/55 | 120 | 120 through 432 |
| B/D, B/E, C/D, C/E | 14/55 | 112 | 112 through 432 |

This extends the name-sensitive finding to a distinct first-character
contrast. The two longer names share the original first six characters,
and the block at offset 112 remains identical to the baseline, yet every
aligned block from offset 120 onward differs. No change in recorded
initial TCP payload size is observed. Therefore, a simple claim that
arbitrary name edits change only one block is not justified. A shift in
serialized/padded fields, chained or variable encoding, or additional
dependent metadata could explain the result. Next: check shifted
eight-byte block equality across the full observed first windows
(especially ±8), and verify candidate record boundaries, before
attempting to identify a specific encoding. No raw bytes or independent
identity generation established.


### Shifted-block alignment check

On the five existing A1/B/C/D/E captures the next occurrence of the
candidate eight-byte marker was at offset 440 in all five, confirming
the same initial candidate length independently of TCP segment sizes.
Comparisons of the forty baseline blocks from offset 120 onwards at
relative shifts -16, -8, 0, +8 and +16 bytes show:

- B and C: 40/40 equal at zero shift, zero matches at all four nonzero shifts.
- D and E: zero matches at every tested shift (40, 40, 40, 39 and 38
  eligible blocks respectively).

This rejects a simple whole-block shift of the observed suffix within
the tested range. A non-aligned shift in underlying serialized data
before an opaque block transform is not excluded, nor are other
dependent encodings. It does not identify a cipher. Next: compare
same-length eight-character names differing at the last character,
and same-length nine-character names differing at the last character.
If changes remain local at each fixed length, that favors local block
effects with length-dependent serialization, rather than a universal
downstream chaining interpretation. No further packets were transmitted
for this offline check.


### Fixed-length eight/nine-character controls

The owner returned the D/F/E/G comparison in the planned order:
eight-character name contrasts (last character differing) and
nine-character name contrasts (last character differing). D/F and
E/G each share 120 leading bytes and 54 of 55 aligned blocks; only
block 120–127 differs. Each of the four cross-length comparisons
shares 120 leading bytes and 15/55 aligned blocks; every aligned block
from offset 120 through 432 differs. All reported pairs have identical
receiver windows and SYN anchoring in both directions.

Combined with the six-character controls at offset 112, this establishes
local name-sensitive block changes at multiple fixed string lengths,
and length-dependent changes throughout the remaining window. It does
not establish the exact serialization, cipher or key, and does not
identify a UUID field. The next step is private offline analysis of
the original A1/A2/B/A3/C/D/E/F/G captures to compare complete candidate
records, block recurrence and field-alignment hypotheses, rather than
more speculative live changes. Do not publish original payloads.


### Full private capture matrix — shared stereo control records

The owner supplied all nine original controlled PCAPs. New offline CLI
`python -m openwiim_lab.handshake_matrix` compares the first receiver
and first four master marker-bounded candidates across up to 16 inputs.
It groups exact byte equivalence and reports ordinal, length, and
aligned differing offsets without exporting any raw bytes or fingerprints.
All comparisons use SYN-anchored, gap-free prefixes and require subsequent
markers, not a presumed final record length. Ordinal equality is not a
decoded message type.

Sixteen original PCAPs (nine controlled plus seven historical) yielded
14 eligible sessions, 91 session pairs; six observed sessions lacked
the required complete candidate windows and were skipped.

| Candidate | Nine controlled Pro stereo captures | All eligible sessions |
| --- | --- | --- |
| RX1, 440 B | One exact class (9/9) | Four exact classes |
| TX1, 440 B | Seven exact classes (three baseline/restored identical, six name contrasts) | Twelve exact classes |
| TX2, 240/256 B | One exact class (9/9, 240 B) | Six exact classes |
| TX3, 384/792 B | One exact class (9/9, 384 B) | Two exact classes (11 stereo, 3 theater) |
| TX4, 168 B | One exact class (9/9) | Two exact classes (11 stereo, 3 theater) |

In particular the first receiver candidate and master candidates 2–4
are identical across all controlled name variants. Only master
candidate 1 changes. The historical Pro and Ultra stereo references
have exactly identical third and fourth candidates to the new idle
Pro tests. The three historical Ultra theater sessions have an
identical 792-byte third candidate and a 168-byte fourth candidate
differing from the stereo fourth candidate at offset 152 only.
This partitions the observed records by capture family, not a
demonstration of codec negotiation or message semantics.

The earlier Pro stereo reference and current original-name baseline
differ only at master TX1 offset 296 and receiver RX1 offset 304.
Their 240-byte TX2 differs throughout offsets 120–232 (15 aligned
blocks); TX3 and TX4 are exact matches. The old and current tests
were not controlled for state, so these changes do not identify
volume, mode, playback, clock or identity subfields.

An all-offset aligned-block equality search inside TX1 (suffix from
112) finds only three matches between the six- and eight-character
baseline variants (offset pairs 112/112, 168/224, 312/336). The
eight- and nine-character variants share only 112/112 within that
suffix. This further rules out simple whole-block relayout and
remains compatible with length-dependent serialization, but no
particular transform is established.

Next: concentrate on the first master candidate and supported
vendor SDK/firmware documentation; no need to regenerate known
stereo records 3/4 in order to analyze identity. Their reuse in a
new session with an independent identity has not been validated.
Do not infer a key, UUID location, plaintext or generic sender.
The nine private raw captures remain outside Git. Four new matrix
unit tests, 56 total Python tests and the existing JS smoke test
passed. No network commands were issued by the implementation.


### Additional vendor control SDK candidate

The public MIT-licensed Linkplay2020/wiim Python control SDK uses
`multiroom:JoinGroup:IP={leader_ip}:uuid={leader_uuid}` toward the
follower, unlike the earlier JoinGroupMaster API without an explicit UUID.
This is a distinct source-supported path to test (see SDK_RESEARCH.md).
It does not establish a native sender or bypass the need for the opaque
control exchange. A no-replay, no-audio test using the lab's own unused
identifier and the existing isolation/safety checks is the next
focused hardware experiment; no new device calls made here.


### Explicit UUID JoinGroup — first isolated no-replay probe

The operator tested the SDK-derived follower-side JoinGroup command
with the NUC address and the lab's own identifier. The Mini began
standalone, API returned OK, TCP 24012 and 25012 connected and 440
receiver control bytes arrived. After join the Mini reported group=1,
NUC master IP and empty master_uuid. The existing expected-signature
guard rejected the initial control bytes and stopped the experiment
after one clock response, without sending any control records or audio.
The receiver was standalone again after disconnect. No independent
identity was registered at the observed snapshots.

Private offline comparison against the supplied captures is significant:
the newly observed RX1 SHA-256 exactly matches the first receiver
window of **all nine** controlled Pro-to-Mini captures, not the older
Pro and Ultra stereo reference windows. The previously measured
difference between old and current RX1 is one aligned block at offset
304. Thus the signature difference is not unique to SDK JoinGroup;
it is an already-observed receiver state class. The exact fingerprints
remain private. The guard was correct to stop; it must not be changed
in any replay-capable script to allow old reference records against
the new receiver signature.

Next: create separate explicitly no-replay/no-playback probe copies
allowing only the current measured receiver signature. Compare ordinary
JoinGroupMaster and SDK JoinGroup with identical wait conditions,
and inspect the reported UUID before/during/after disconnect. The first
SDK result does not prove that the UUID will remain blank after a longer
control wait, nor does it demonstrate independent UUID registration.


### Paired current-signature no-replay probes

The owner repeated both JoinGroupMaster and SDK explicit-UUID JoinGroup
with the current verified RX1 signature in isolated no-replay/no-playback
copies. Both API calls succeeded, both clock/control TCP connections
opened, both received the same 440-byte RX1 and no master control
records or audio frames were sent. Clock replies were 71 and 70
respectively. Both gave group=1, NUC master IP, empty master_uuid
through the pre-disconnect checkpoint and no audio TCP session.
After disconnect, ordinary JoinGroupMaster still reported grouped at
the sampled checkpoint, whereas SDK JoinGroup reported standalone.
This is one comparison, not a general cleanup guarantee. No independent
UUID registration was demonstrated by the SDK command alone.

Follow-up on a literal display-name announcement: the observed
SearchGroup JSON in four original captures contains exactly the fields
WMRM, uuid, IP, version, eth, slavelist and channels, not a name field.
The known controlled names were not found in TX1 as ASCII, UTF-16LE,
UTF-16BE or ASCII hex (upper/lower) in seven available name variants.
An older stereo capture also includes a master-initiated TCP request
to the follower's UPnP /description.xml at port 49152. This is the
opposite direction to a follower retrieving a software master name;
it does not establish that the receiver reads a master's UPnP description.
Next: passively observe all relevant traffic between the NUC and spare
receiver during one no-replay join, including any discovery requests;
evaluate a standard own-identity UPnP description only if justified.
No undocumented name argument or speculative control writes tested.


### Additional discovery observation during SDK no-replay join

A further SDK no-replay probe completed with 72 clock replies, no
control records or audio, NUC master IP and empty UUID before
disconnect; receiver reported standalone afterwards. A simultaneous
60-second filtered Ethernet capture transcript (receiver host filter,
TCP 24012/25012 excluded) reported 220 packets, no kernel drops.
Nine TCP SYN requests were NUC-initiated HTTPS API connections to
the receiver; no receiver-initiated TCP connection to the NUC on
another port was observed. The receiver advertised its own
_linkplay._tcp, Spotify Connect, AirPlay and RAOP mDNS names; the
transcript also included one receiver-originated UDP packet to the
reference Pro's SSDP port prior to the join, with unknown content.
Some mirrored multicast packets are duplicates. No direct receiver
request for a NUC name or UPnP description was visible. The host
filter does not establish absence of other traffic on the network,
and proactive discovery announcements/cached metadata remain possible.
Next optional constrained test: resolve the observed _linkplay._tcp
service schema, consider an explicitly original lab-name announcement
without claiming vendor identity, and repeat no-replay join. Avoid
speculative hidden fields or live encrypted record mutations.


### Linkplay DNS-SD identity schema

A read-only owner LAN browse of _linkplay._tcp resolved eight distinct
physical devices (duplicate IPv4/IPv6 browse entries for each).
All announce SRV port 59152, with display name as the service instance.
TXT keys: bootid, upnp, security, MAC, uuid. All report upnp=1.0.0;
seven report security=https 3.0, one https 2.0. The UPnP-style UDNs
are formatted as uuid: plus a hyphenated 32-hex value, consistent
with the 24-hex Linkplay ID followed by its first eight hex characters
in the previously identified devices. Exact device IDs, MACs, boot IDs
and names are private. This supplies a concrete schema for an original
lab identity, rather than copying another device's identifiers.
Next: verify what service is actually served on the advertised port
using read-only HTTP/HTTPS description requests before making a
temporary own-identity advertisement. SRV/TXT metadata alone is not
proof of what protocol the port implements, and does not establish
that WMRM receivers use mDNS for master identity registration.


### HTTP description endpoint and temporary own-identity probe

The owner's Mini answered plain HTTP GET /description.xml at the
mDNS-advertised port 59152. An HTTPS attempt timed out. XML describes
a UPnP MediaRenderer with friendlyName, manufacturer, model, UDN,
short uuid, and AVTransport/ConnectionManager/RenderingControl plus
vendor-specific services. The short 24-hex ID and 32-hex UDN agree
with the suffix rule observed in DNS-SD. The DNS-SD security TXT
does not prove TLS on the description port.

Added optional `python -m openwiim_lab.identity_advertise` for a
temporary original identity only: explicit local IPv4 bind,
GET/HEAD /description.xml, own generated UDN, actual local interface
MAC for optional Avahi publication, unique boot ID, and original
display name. The HTTP probe accepts only requests from the explicit
receiver and local validation address; it does not implement any UPnP
control service, HTTPS API, speaker function or audio. The advertised
service is a metadata-only lab marker, not a fully compatible WiiM
player. It intentionally omits the vendor HTTPS security capability
rather than falsely advertising it. Avahi may advertise on multiple
local interfaces according to its configuration; stop publication
with Ctrl+C after the test. No actual device MAC/UUID copied.

Run on the NUC with its own unused lab ID and spare receiver
addresses, verify the local description and mDNS instance, then
run the existing SDK no-replay/no-playback probe with the reference
master isolated. The only experimental variable is the additional
metadata advertisement/endpoint. Watch for receiver HTTP requests
and master_uuid changes. Negative result is limited to this minimal
metadata probe; it does not rule out a more complete discovery
implementation. No device commands were executed here. Four new
tests, including loopback HTTP GET, rejection of extra paths and
POST, UDN and Avahi metadata, pass; 60 total Python tests and the
existing JS smoke test pass. Actual LAN advertisement and receiver
response still need hardware verification.


### Hardware test of the own-name metadata advertisement

The temporary OpenSurround-Lab service published successfully on the
NUC. The operator retrieved its HTTP description and resolved the
own short ID and formatted UDN through _linkplay._tcp on port 59152.
Avahi advertised both IPv4 and IPv6 and a loopback entry; only the
explicit IPv4 HTTP bind is served. Two requests were logged from
other peers (denied by the peer gate) and one local validation;
no receiver HTTP request was reported in the supplied endpoint
output. The mDNS advertisement intentionally omitted the vendor
security capability. A corresponding isolated SDK no-replay join
returned OK, 72 clock replies and the current 440-byte RX1, but the
master UUID was empty throughout all reported snapshots. It remained
grouped with NUC IP at the sampled post-disconnect checkpoint.
No audio or master control records were sent.

Thus the minimal own-name/UUID advertisement is operational for
discovery but did not register a WMRM master identity. This is a
bounded negative result, not a proof that all complete UPnP or
vendor-specific discovery implementations are irrelevant. Stop the
temporary advertisement and explicitly ungroup the spare receiver
before restoring the reference master. Further discovery variations
are deferred in favor of understanding TX1 serialization/encoding
and obtaining supported native sender documentation. The observed
post-disconnect behavior again precludes treating disconnect as
guaranteed ungroup.


### Bit diffusion in the nine controlled name captures

Extended the offline matrix with changed-block Hamming distances (counts of
different bits, not byte values). Measured on the existing controlled captures:

| Comparison | Changed aligned blocks | Different bits per changed block |
| --- | ---: | --- |
| A1/B, six-character single substitution | 1 (112) | 32/64 |
| A1/C, six-character single substitution | 1 (112) | 32/64 |
| B/C, six-character variants | 1 (112) | 30/64 |
| D/F, eight-character single substitution | 1 (120) | 37/64 |
| E/G, nine-character single substitution | 1 (120) | 30/64 |
| A1/D, length change | 40 (120–432) | mean 31.15/64 |
| D/E, length change | 40 (120–432) | mean 32.50/64 |

In particular a fixed positional XOR mask or bit/byte permutation alone
cannot explain a single-character substitution diffusing to more than eight
output bits, assuming the rest of the input is unchanged. The observations
are consistent with nonlinear block-local encoding, but do not identify
a cipher, plaintext serialization, key, integrity scheme, or authentication.
The large suffix difference across lengths is not proof of chaining.
No new replay, device write, or key recovery was attempted.

Next informative normal-hardware control: compare two same-model Pro units
with the same display name, matching firmware/settings if possible, paired
one at a time with the same spare receiver using WiiM Home. Capture an A/B/A
sequence and restore the original names/topology afterward. This can separate
some master-specific variation from name and model differences; remaining
MAC, UUID, hardware, boot and device-specific fields are still confounded.
Do not interpret a differing block as the UUID itself. Confirm mirrored
traffic is visible for each master before collecting. No synthetic handshake
or reference replay is needed for this comparison.

### Offline protocol analyzer follow-up

See [protocol analyzer results](PROTOCOL_ANALYZER.md) for the phase sweep,
cross-slot recurrence, descriptive entropy and fixed APK indicator inventory
on the existing 16 captures and owner-provided app. These new structural
measurements support investigating eight-byte encoding units but do not
identify the cipher or produce an independent master identity.

### Legacy master interoperability follow-up

[Legacy master research](LEGACY_MASTER_RESEARCH.md) confirms normal Arylic
master/Mini grouping with the same clock/control ports, independent
marker families, and a 432-byte first master candidate. Two sessions
have identical initial bytes. No readable handshake or audio test in
this capture; independent identity remains unresolved.
