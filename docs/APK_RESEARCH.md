# WiiM Home static research — 3.6.15.261208

Research date: 2026-12-26. Static analysis of a user-supplied XAPK (base APK,
four DEX files; XAPK SHA-256
`2bda6873718c76dd6d40b954dbbe5e125b2f63808210a964a47f0efc361c7695`); no APK execution, no firmware modifications. Only protocol
facts and independent observations are published. Do not commit the APK,
decompiled source, device identifiers or packet captures.

## Evidence tiers

- **Hardware verified:** observed on a WiiM Ultra + two WiiM Pro receivers.
- **APK evidence:** exact literal or behavior traced in the Android app; not
  automatically a firmware feature.
- **Candidate:** a hypothesis to be tested; no writes enabled.

## Saved group activation

Hardware verified in both directions between existing multiroom (type 0)
and Home Theater (type 3) profiles. The app builds a JSON object with
`group_id` and `slavelist` (array of objects with `ipv4` and `uuid`), then
URL-encodes the JSON suffix after the literal
`multiroom:setcurrentnamegroup:`. Source location: classes3.dex, code item
0x2ad00c. The app resolves the member address by UUID; saved profiles
themselves need not contain IP addresses. The lab restricts its activation
to registered members, revalidates identities, sends once, reads back both
active topology and current profile ID. It does not create, edit or delete
profiles. Device observations show unchanged member volume and ordinary
`channel` settings during the two tested transitions. Do not infer Home
Theater from the `surround` flag.

## Extended channel mapping — 5.1.2

**The APK contains explicit external height-speaker setup and management.**
classes2.dex contains resource names for adding height speakers, choosing
two separate compatible speakers or a single stereo device, and selecting
Top Front / Top Middle / Top Rear placement. classes3.dex contains
`FragHeightSetup`, `FragHeightManage`, `FragHeightComplete`,
`FragHeightSpeakerPosition`, and `FragHeightAudio`. The height management
screen reads saved Slave.channel values and selects left/right/pair
targets (classes3.dex code items 0x4e59b8, 0x4e5d04, 0x4e5fe4).

| Saved Slave.channel | Meaning | Evidence |
| --- | --- | --- |
| -1 | Ordinary multiroom | Hardware |
| 3 | Center | Hardware |
| 10 | Surround pair | Hardware |
| 11 | Height left | APK mapping |
| 12 | Height right | APK mapping |
| 13 | Height stereo pair | APK mapping |

Live `group_channel` values 11–13 are **candidates**, not physically
verified. For live roles 3 and 10 the corresponding saved `channel`
values have been verified. This is stronger evidence than UI strings
alone, but does not establish that Ultra firmware supports height roles or
that the Bar distributes native height audio externally. Do not equate
successful profile registration with actual decoded height audio.
The UI shows candidates separately; activation refuses unknown theater
roles. No height-profile writer is implemented.

Other APK evidence: `soundbar_per_channel` is a room-correction mode,
and `atmos_stream_info` / `atmos_state` occur in UPnP event handling.
These are not proof of Atmos decoding on Ultra.

## API candidates (not automatically sent)

| Command | Evidence/status |
| --- | --- |
| multiroom:setcurrentnamegroup: | Hardware verified for existing profiles |
| multiroom:savenamegrouplist: | APK literal; profile writer, unverified |
| multiroom:SlaveChannel: | APK method referencing a role integer; wire semantics not yet documented |
| multiroom:GetNameGroupPingSuggestion | APK literal; read candidate |
| multiroom:GetNameGroupPingTestResult | APK literal; read candidate |
| multiroom:NameGroupPingTest: | APK literal; likely initiates test |
| multiroom:ConfigGet:leadtime | APK literal; read candidate |
| multiroom:ConfigGet:realtime_cache_limit | APK literal; read candidate |
| multiroom:get_source_cache_time | APK literal; read candidate |
| multiroom:subwooferGetPairInfo | APK literal; read candidate |

See the follow-up [Extended channel research](EXTENDED_CHANNELS.md) for
traced product gates, profile writer transport and targeted getter probes.

## Next experiments

1. Product gates and save transport are traced in the follow-up. Firmware
   capability and placement-setting requests remain open.
2. Collect read-only Ultra/Pro capability and UPnP descriptions. Where a Bar
   is available, compare its saved profiles and reported topology without
   changing anything. Do not buy hardware solely on the APK findings.
3. Study the local leader-to-follower traffic on an authorized network
   capture. Establish channel count, clock/timestamping and transport
   before attempting extra roles.
4. Only after a writer and a recovery path are established, run an isolated
   low-volume test on a spare device. Confirm identity, saved profile,
   actual channel output and synchronization independently using
   independently generated channel-test audio.
5. Native 5.1.2 requires actual height-channel decoding; simulated/upmixed
   heights are a separate OpenSurround research option.

## Follow-up native stereo control research — 2026-12-27

A subsequent static DEX/native-library inspection and offline comparison of
Pro/Ultra control records are documented in
[native stereo research](NATIVE_STEREO_RESEARCH.md). The APK contains
general DES/ECB, Blowfish and DESede references, but at least one DES path
appears related to jCIFS/SMB, not established WMRM behavior. The repeated
eight-byte control block structure remains an observation, not verified
encryption. Device-side WMRM negotiation may be implemented in firmware
rather than the app. No proprietary binaries or code are published.

### Static WMRM/crypto indicator follow-up

See [protocol analyzer results](PROTOCOL_ANALYZER.md#static-apk-indicator-inventory)
for bounded exact DEX string counts and native ASCII indicators. Co-occurrence
of WMRM and DES in classes3.dex is confounded by jCIFS; no crypto call-site
relationship to WMRM established.

### Method-reference follow-up

[Static DEX cross-reference research](APK_XREF_RESEARCH.md) identifies
an explicit join-to-OkHttp path, no direct selected crypto reference
in group-indicator methods, and a sole short crypto path through
PSK property processing. The app control-client hypothesis is strengthened;
no cipher or native sender identified.
