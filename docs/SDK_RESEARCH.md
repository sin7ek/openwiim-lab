# SDK and Spotify Connect interoperability research — 2026-12-27

## Observed persistent group discovery

On the owner's existing WiiM hardware, saved theater and experimental
height-profile names created by the Lab were visible alongside standalone
devices and other groups in Spotify Connect. The screenshot and actual
device/group identity data remain private. Visibility verifies profile
advertisement to the Spotify client, not successful streaming to that
profile, native height decoding or independent audio channels.

WiiM documents persistent groups as separately selectable in Spotify:
[WiiM Persistent Group](https://faq.wiimhome.com/en/support/solutions/articles/72000632790).
Spotify's [commercial hardware technical requirements](https://developer.spotify.com/partner/documentation/commercial-hardware/implementation/requirements/technical)
describe single group announcements and Device Aliases. Its
[ZeroConf API](https://developer.spotify.com/partner/documentation/commercial-hardware/implementation/guides/zeroconf)
specifies the read-only discovery query and aliases array. The local follow-up below confirms aliases advertised by the real WiiM
Ultra leader. Spotify's eSDK
does not implement the partner's audio distribution protocol.

### Read-only local verification
On the same authorized LAN, browse `_spotify-connect._tcp` with
`avahi-browse -rt _spotify-connect._tcp`. Resolve the advertised IP,
SRV port and TXT CPath, then use an HTTP GET to that observed endpoint
with `action=getInfo&version=2.10.0`. Do not guess the port/path, send
login/addUser/reset actions, or attempt to obtain tokens. Only retain
remote name, group status, library version, and alias names/group flags
locally; redact names, unique IDs, keys and addresses before sharing.
Compare saved group names with aliases and standalone announcements.
If the aliases are absent, do not infer an implementation from the
Spotify client's screenshot alone. A later selection/activation test
would require separate low-volume hardware confirmation.

### Hardware-confirmed alias advertisement — 2026-12-27

The owner's mDNS browse resolved the Ultra's physical device service at
TCP 5356 with CPath /zc, VERSION=1.0 and Stack=SP. Other discovered
physical WiiM endpoints included port 5357; paths varied on other brands.
No separate mDNS instances corresponding to the six displayed group names
were observed in that browse snapshot.

A read-only GET to the Ultra's advertised endpoint returned status 101,
groupStatus "NONE", an empty remoteName, libraryVersion
3.217.77-gbbec7ab7, and seven aliases: one standalone name flagged
isGroup "false" and six saved-group display names flagged isGroup
"true" (JSON strings). All six names correspond to the earlier Spotify
picker observation, including three Lab-created experimental profiles.
The actual names and device identifiers are intentionally omitted here.

This establishes that the physical Ultra exposes the persistent profile
names through Spotify ZeroConf Device Aliases, even with groupStatus
"NONE" in this response. That field alone does not establish WiiM's
active topology. Alias advertisement is not evidence that selecting a
profile activates the correct roles, or that Spotify produces
independent surround or height channels.

### Correlation with the WiiM saved-profile API

A subsequent read-only comparison against multiroom:getnamegrouplist
confirmed an exact name match for all six group aliases. Four matched
group_type 3 profiles (including all three experimental profiles), and
two matched group_type 0 profiles. The standalone alias matched no
saved profile, as expected. The comparison returned id_match=false
for all seven aliases; it required a non-null alias.id and group_id,
so the result cannot distinguish absent fields from unequal identifiers.
No direct ID correspondence was demonstrated.

A follow-up schema-only query confirmed that every alias has exactly
three fields: name, id and isGroup, all non-null JSON strings. Every id
is exactly one character long, including the standalone alias. This
supports a compact endpoint-local selector hypothesis. A later query
confirmed unique sequential string values "1" through "7", in the
advertised alias order: "1" is standalone and "2"–"7" are groups.
Stability across profile edits, reboots or firmware changes and the
relation to stored-profile IDs remain untested.

An initial topology monitor ran for 72 seconds and repeatedly reported
slaves=0, surround=0 and group_type=-1 on the Ultra. No active group
transition was captured. The operator subsequently confirmed selecting the experimental group
alias and that the Spotify app indicated playback during this interval.
No acoustic output was checked and no physical-player playback status
was captured. Thus this is a negative observation for visible topology
activation under the tested conditions, not proof that Spotify failed
to deliver audio or that the alias cannot activate a group.

### Profile switching during Spotify playback — follow-up monitor

The owner supplied a follow-up read-only monitor log collected in the
context of the requested Spotify destination-switching test. The Ultra
reported mode 31, status play, advancing curpos and a Spotify source.
The two saved profile IDs (redacted here as A/B) switched A → B → A → B.
The active theater topology changed from two followers (roles 10 and 3)
to three (roles 10, 3 and 13), back to two, then to three again. The same
spare Mini was added twice with group_channel 13 and channel 0.
The existing center and surround assignments persisted.

| Relative sample time | Saved profile | Active roles | Playback |
| --- | --- | --- | --- |
| 0 s | A | 10, 3 | play |
| 5 s | B | 10, 3, 13 | play |
| 15 s | A | 10, 3 | play |
| 25 s | B | 10, 3 | play |
| 27 s | B | 10, 3, 13 | play |
| 32 s | B | 10, 3, 13 | pause |
| 35–40 s | B | 10, 3, 13 | stop |

During the observed play samples, curpos advanced from 120909 to 150540
without resetting; offset_pts remained 27986. Neither uninterrupted
acoustic playback nor independent height audio is established by these
fields. At the second A-to-B switch, the saved profile ID changed before
the active topology was observed to change, illustrating why a
read-after-write/selection check must poll both separately. The queries
are sequential, not atomic; the approximately two-second sample interval
does not measure exact convergence latency. The group persisted after
pause/stop. The earlier standalone observation is retained as a distinct
test, not erased by this positive follow-up.

Active role-13 topology switching while the Ultra reports Spotify
playback is verified twice by the API log. The operator subsequently
confirmed that switching during this test was exclusively through the
Spotify app, without using WiiM Home. Thus Spotify-only switching of
the stored theater and experimental role-13 profiles is hardware/API
verified. The exact timing of individual picker actions, stable alias-ID
mapping, uninterrupted acoustic playback and independent height audio
remain unverified. Next: if needed, compare group names to current
profile IDs locally; measure actual receiver output separately.

## SDK availability and candidate sources

| Source | What is established | Relevance / limitation |
| --- | --- | --- |
| [Linkplay A31 manufacturer manual (mirror)](https://www.manualslib.com/manual/3584514/Linkplay-A31.html?page=4) | Historical manual mentions SDKs for iOS, Android and PC | Evidence of SDK offering; not a current SDK download, terms, source or proof of WMRM sender API |
| [Linkplay contact](https://www.linkplay.com/contactus) | Manufacturer contact channel | Request supported local WMRM integration documentation, sender/receiver capability negotiation, identity, clock and permitted platform/license scope |
| [WiiM Products HTTP API v1.2](https://www.wiimhome.com/pdf/HTTP%20API%20for%20WiiM%20Products.pdf) | Public local control API | Not a native audio sender SDK |
| [Arylic developer HTTP API](https://developer.arylic.com/httpapi/) and [interface matrix](https://developer.arylic.com/docs/) | Linkplay-device control APIs; router-mode group join documented | Useful for legacy device interop; not a WMRM wire specification |
| [pywiim](https://github.com/mjcumming/pywiim) | Community library, local control over HTTP/UPnP | Existing upstream integration track; does not establish a native sender implementation |
| [Spotify eSDK onboarding](https://developer.spotify.com/business/documentation/commercial-hardware/onboarding) | Linkplay is listed as a Systems Integrator; commercial eSDK access is gated by approval and agreements | Official interoperability explanation; do not assume public redistribution or native WMRM audio transport |

A vendor-account public MIT-licensed Python control SDK, [Linkplay2020/wiim](https://github.com/Linkplay2020/wiim), was additionally located. Its README and Python source describe HTTP/UPnP control, not a native audio sender. The [controller join implementation](https://github.com/Linkplay2020/wiim/blob/main/src/wiim/controller.py) and [command constants](https://github.com/Linkplay2020/wiim/blob/main/src/wiim/consts.py) use the follower-side HTTP command `multiroom:JoinGroup:IP={leader_ip}:uuid={leader_uuid}`, explicitly passing a formatted leader UDN. This is distinct from our prior JoinGroupMaster probe, which did not supply a UUID. The SDK's formatting heuristic is not a wire specification. This suggests a focused no-replay experiment with our own unused lab identifier, a confirmed standalone spare receiver, real reference master isolated per existing safeguards and no audio sent. A first isolated no-replay probe subsequently returned OK and opened clock/control TCP connections, but master_uuid remained empty at the observed snapshots. The original signature guard stopped after one clock response because the receiver window belonged to the current controlled capture class, rather than the older reference class. No control/audio bytes were sent and the receiver returned standalone. A paired current-signature no-replay comparison subsequently completed with 71 ordinary and 70 SDK clock responses, no audio or control record writes, and empty master_uuid throughout both pre-disconnect sequences. Thus the explicit UUID argument alone did not register the independent UUID in these tests. The SDK probe was standalone at the post-disconnect checkpoint, unlike the ordinary probe; further playback remains unverified.

No publicly downloadable current vendor WMRM sender SDK or separate official
WiiM native transport SDK was located in this search. This is not a claim
that either is nonexistent. Historical SDK evidence may refer to control
clients rather than a software master. Request the authorized current
developer offering before assuming any embedded binary is usable on
x86-64 Linux. Distinguish open-source components from vendor/proprietary
code and licensing. Do not copy SDK binaries or protected firmware into
the public repository. Existing packet research continues independently.

Proposed SDK questions: Does a supported Linux/x86-64 master API exist?
Can it send distinct stereo streams per receiver? Is WMRM 4.3 documented?
How are identities, session lifecycle, media format negotiation and clock
alignment managed? What are the licensing requirements for an open-source
integration? Is there a supported means to expose persistent profiles via
existing hardware without implementing a Spotify client?

Research date 2026-12-27. No SDK acquired, no manufacturer contacted, and
only read-only discovery queries executed on the owner's hardware.

The minimal own-name mDNS/HTTP description probe was hardware-tested: the original lab identity resolved in discovery and served local XML, but the SDK no-replay join still reported an empty master UUID. No receiver HTTP request was reported. This does not rule out a complete vendor discovery implementation; further variants are deferred in favor of native TX1 research.


### Follow-up public implementation search

A further search for WMRM/Linux sender implementations and the observed
clock/control ports located public control clients, not a native software
master. The [vendor Python SDK](https://github.com/Linkplay2020/wiim),
[Home Assistant LinkPlay integration](https://www.home-assistant.io/integrations/linkplay),
and [Arylic HTTP API](https://developer.arylic.com/httpapi/) cover device
control and grouping. None of the reviewed descriptions establishes a
supported third-party native sender. This is a bounded search result;
no SDK availability or licensing conclusion follows from absence of a
public download. The useful manufacturer request is for an authorized
WMRM master SDK/interface for Linux x86-64, independent own identity,
individual receiver streams, supported formats and synchronization.

## Own-device visibility milestone — 2026-12-27

The owner supplied a screenshot of the Windows WiiM Home device list
showing the distinct experimental OpenSurround-Lab entry between
physical players, after enabling the optional own-identity read-only
RenderingControl GetControlDeviceInfo response. The app discovery
probe advertises _linkplay._tcp and serves its own device description,
static HTTP status, a minimal SCPD, and the single SOAP getter.
Earlier Windows discovery requests to that action returned 501;
visibility was observed after the implementation was added.
This sequence supports the getter as relevant to discovery, but does
not isolate it from the other simultaneous description changes.
Android visibility, selection, settings, grouping, playback and
native WMRM integration are not established by this screenshot.
The screenshot is kept private. No vendor identity was copied.

## Android SSDP differential experiment

Owner capture shows the Android phone sending multicast SSDP searches and
_linkplay._tcp mDNS queries; both legacy Audio Pro speakers continued
advertising during a temporary disappearance and later returned.
No causal connection to the lab probe is established. The capture is private.

Keep the existing identity_advertise --advertise --app-probe HTTP/mDNS
server running with the phone explicitly authorized. Run separately:

```sh
python3 -u -m openwiim_lab.ssdp_identity \
  --bind "$LAB_IP" --phone "$PHONE_IP" --id "$LAB_ID" --seconds 120
```

Use the same lab IP, ID and HTTP port as the existing probe. The responder
only answers standard IPv4 multicast M-SEARCH from the one authorized
phone, advertises its own root, UUID, MediaRenderer and RenderingControl
targets, and points to the existing HTTP description. It sends unicast
responses from an ephemeral UDP source port; no NOTIFY, security claims,
vendor identity, state changes or playback. Runtime and replies are
bounded. The advertised cache lifetime is 30 seconds.

Compare Android discovery with the responder off and on; close/reopen
the app in both conditions. Record SSDP reply and HTTP/SOAP route logs
and device-list visibility. A lack of replies may mean unsupported ST,
no IPv4 search on that interface, or multicast delivery problems. A
reply alone does not establish app acceptance. Socket behavior on the
target NUC and Android acceptance remain to be tested.

### Android differential results

The observed SSDP requests targeted WFADevice, InternetGatewayDevice,
MediaServer, and ContentDirectory, not an advertised renderer target.
No SSDP replies were expected for those searches. A subsequent capture
of TCP destination ports 443 and 59152 contained 4,505 packets with no
IPv6 packets observed. The authorized Android phone sent 179 packets to
the reference Pro on 443 and 53 on 59152 (including 14 and 4 initial SYN
packets respectively); no packets from that phone to the lab IP on
either port were observed. Another LAN peer contacted the lab on both
ports. These are capture observations, not proof of an Android rejection
rule or absence of all network traffic.

Both legacy Audio Pro A10 MkII devices temporarily appeared offline
under their UUIDs in Android. The NUC could not connect to their ports
80 or 443, but HTTP on 59152 returned a 404 for the HTTP API route.
Their UPnP descriptions and read-only GetControlDeviceInfo SOAP calls
on 59152 succeeded and returned their correct names, WMRM 4.2 and
security_version 3.0. The Arylic S50 Pro (WMRM 4.2) and WiiM Mini
(WMRM 4.3) also returned valid descriptions and SOAP status.
This establishes a working alternative metadata path, not the cause
of Android's offline display.

Static references in the supplied Android APK show _linkplay._tcp,
Android NsdManager.resolveService, a DNS-SD resolution callback
reading uuid/security/bootid (empty defaults in that callback), a
subsequent DNS record query, GetControlDeviceInfo and getStatusEx.
Other routines distinguish http, https, https 2.0 and https 3.0.
No dynamic execution or proof of a mandatory TLS advertisement follows.
Do not claim a vendor security capability not implemented by the lab.

Independent native WMRM integration remains the priority. The extracted
legacy library exports wmrm_config, wmrm_update, wmrm_get_slave_list,
wmrm_has_slaves, wmrm_join_group and sound functions; signatures,
callback contract and own-identity behavior still require validation
in network-isolated emulation before any live grouping test.

### Legacy master configuration discovery

The owner supplied MIPS disassembly of wmrm_config. Static address
resolution against the privately extracted matching ELF maps its
comparison operands to max_bitrate, min_bitrate, max_send_bitrate,
max_cache, skew_high_threshold, skew_low_threshold, compress_algrithom
(original spelling), mp3mono, mp3, pcm, alac, opus, realtime_leadtime,
and leadtime. This proves these identifiers are referenced by the
configuration routine; it does not yet establish argument types,
valid ranges, units, actual codec support, receiver compatibility,
or latency/synchronization performance. No live call, vendor keys,
firmware or binary contents are included.

### Pro beta OTA observation

A second Pro was wired to a dedicated access-point LAN port without
changing the reference Pro firmware. The app reported no beta available.
The private classic Ethernet capture contained 2,252 packets spanning
241 seconds. Filtering by the test Pro's observed Ethernet MAC yielded
452 source frames and 400 destination frames. Source frames included
104 IPv4 TCP, 320 IPv4 UDP, 17 IPv6 UDP, four ICMPv6 and seven ARP.
No source DNS queries to port 53 or global unicast TCP/UDP destinations
were observed in the parsed traffic. The only observed IPv4 TCP
destinations from that MAC were TCP 10101 on the reference Pro (97
packets) and TCP 49152 on another local player (seven packets, including
an HTTP device-description request). UDP 10006 toward the reference Pro
accounted for 269 packets. The purpose of those local ports is not
established by this capture.

No OTA server, download URL, manifest or firmware bytes were identified.
No conclusion about whether the device made an update request outside
the observation window, via an uncaptured path, or via a cached/app-side
check follows. Hardware offload or capture placement may limit visibility.
The private PCAP is not committed; no TLS decryption or impersonation
was attempted.

### OTA DNS observation

The owner then supplied local resolver query logs for the wired test
Pro. On 2026-12-27 (Europe/Amsterdam), the device queried
wiimhome-ota-gva.linkplay.com (A at 14:53:57, AAAA at 14:54:18).
The previous PCAP timestamps correspond to 14:54:35–14:58:36 in that
time zone, so both OTA DNS queries predate the capture. The resolver
log additionally shows a cloud telemetry-related hostname query
during the PCAP interval that is absent from the capture; this is
consistent with incomplete observation, subject to clock alignment.
The OTA hostname is directly observed, but whether it is the metadata
endpoint or the binary download host, its protocol, URL path and
response remain unknown. No firmware or private tokens were recovered.

The owner resolved the OTA hostname to an AWS ELB hostname with
api/prd labels in eu-west-1. Port 80 connection failed and HTTPS
HEAD on the root returned HTTP/2 200. The owner then supplied a JSON
response with code "-1", message "appId or projectId not null",
an empty content field and newOta "no". HTTP 200 therefore does
not establish API success. The request ID is omitted.

Static string and reference inspection of the supplied Android APK
found /prod/ota/check and /prod/ota/betaList referenced from a cloud
route mapping, plus getReleaseNote, joinBeta and removeBeta route
strings on cloud-api.linkplay.com; ota-app.linkplay.com is referenced
by an Android BackupOTA firmware-version check and also app update
handling. A legacy awsota host reference exists, but its opaque path
is omitted. No evidence yet ties the /prod/ota/check route to the
device OTA hostname or establishes required parameters, authorization
or firmware URL. No credentials were extracted, guessed or reused.

A single read-only root GET with projectId set to the own device's
reported project label (WiiM_Pro_with_gc4a) returned the same code
"-1" and missing-identifier message. The project label is therefore
not sufficient for that request; whether the GET parameters were
parsed, another identifier is required, or the method differs is
unknown.

The Android BackupOTA implementation has static method references to
CheckFWResp result getters for projectId, domain, imgList, version,
releaseDate, release notes, upgradeWay and newOta; image getters
include fileName, fileSize, imgHash, imgName, imgVersion, uri and
downloadCode. A download-related method references both the returned
URI and downloadCode getter and adds a header. This suggests an
official manifest-based download flow with server-provided download
metadata, not a basis for guessing a URL or access code. No valid
manifest or firmware was received. Continue via normally authorized
update traffic or a vendor-provided research copy; keep the native
WMRM library work independent.

### WMRM configuration ABI verified on owner's NUC

The owner ran tools/wmrm-config-probe.sh against the exact statically
reviewed Arylic ELF in network-isolated QEMU/bubblewrap. It returned
PASS: MP3=1, PCM=0, max_bitrate=320, invalid=1 rejected and value
unchanged. The probe verifies the two-string wmrm_config call and reads
the build-specific exported instance fields after each call. There was
no wmrm_init call, network session or audio. PCM configuration acceptance
does not establish PCM transport or receiver compatibility. The next
step is to validate the runtime callback contract and own metadata
path using the already working isolated initialization harness.
