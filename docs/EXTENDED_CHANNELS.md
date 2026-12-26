# Extended channel research — 2026-12-26

Source: WiiM Home 3.6.15.261208, user-provided XAPK (hash and method in
[APK research](APK_RESEARCH.md)). All findings here are from static analysis
unless explicitly attributed to physical testing. No APK, device IDs,
decompiled source, or captured traffic is published.

## Product gate: Ultimate, not Bar

The bundled `assets/device_settings_config.json` contains distinct settings:
- `heightSetup`: Home Theater setting, product list contains only
  `WiiM_Ultimate`. The current `WiiM_Ultra` is not listed.
- `height_audio`: Sound setting, listed for `WiiM_Bar`, its CN and demo variants.
- Center and surround setup include ordinary Ultra and Ultimate; Bar is
  listed for surround but not external center.

The app also checks `DeviceProperty.isWiiMUltimate(project)` in its
height-setup UI handler (classes3.dex code items 0x3757e4, 0x414fb0).
The helper tests for the Ultimate project string. This is a client-side
gate; it is **not** evidence of whether a different device firmware
implements a height-role writer or has a decoder.

`assets/device_config_info.json` groups internal projects
`WiiM_Ultra_X` and `WiiM_Ultimate` under the display name WiiM Ultimate
and lists product IDs 248 and 257 together. This does not establish a
release date, retail specification, availability or exact per-ID mapping.

## Height group construction, static evidence

The height setup screen passes the current type-3 group and selected
devices into the ordinary surround-group builder (classes3.dex
0x26c9cc → 0x2f01ec → 0x502c78). The builder assigns:
- Left/right separately: saved member channels 11 and 12 (requires both).
- Stereo device: saved member channel 13.
- Group type 3, leader channel 0.

The app saves the resulting group into the list, replacing the same group
ID or adding a new entry, and sets the updater identity (0x236c94).
The same writer serializes the whole saved-profile list (0x2acd2c),
including top-level updater, current_group_id and grouplist. Its individual
groups include group_name, group_id, group_type, update_time, optional
network_type and country_code, channel and slavelist (member name, UUID,
optional ipv4 and channel).

Transport: **POST** to /httpapi.asp (scheme/port selected by device),
raw body starts with `command=multiroom:savenamegrouplist:` followed by
JSON; no query suffix or URL-encoding step at this call site (0x20a2f8,
0x2b2be8, 0x368678). Some app paths resolve country metadata externally;
OpenWiiM Lab does not do this. This is a different transport from the
verified saved-profile activation GET. No POST writer is implemented.
A full-list update may replace data; a downloaded readback is not a
validated restore mechanism.

A separate ordinary LAN role setter constructs
`multiroom:SlaveChannel:<member-ip>:<integer>` on the leader
(0x331750). Alternate device/network paths use other mechanisms, including
a direct follower command. This does not establish that the generic
setter is appropriate for theater height roles. Do not send speculative
commands on active players.

Top Front / Middle / Rear selection is present in UI; internal position
values 0, 1, 2 pass into the setup screen (0x41aa94, 0x41aaf8). A firmware
placement-setting command is not yet established. Group type 1 is known
from saved-profile observations, but its meaning is not verified; the app's
stereo-group reader explicitly selects type 2 (0x50358c). Neither is enabled
for control.

## New read-only probe set

Probes are fixed and separated from the routine scanner. Their presence
and GET usage are traced in the app, not hardware proof of the response
semantics. Exact requests:
- getStatusEx, multiroom:getSlaveList, multiroom:getnamegrouplist
- GetAcousticCapability
- multiroom:ConfigGet:leadtime (0x4506d8)
- multiroom:ConfigGet:realtime_cache_limit (0x4fcac4)
- multiroom:get_source_cache_time (0x450088, 0x4fcac4)
- multiroom:subwooferGetPairInfo (0x20b3f8)
- EQGetChannels with JSON profile TV or Music, channels [3,4]
  (0x41a060 and 0x209a94). This is Bar's height audio EQ/gain interface;
  EQ channel integers are a separate namespace from saved group roles
  11–13. A response to an EQ getter does not prove external height support.

The research UI returns all outcomes, reported project, and raw data.
It intentionally reports firmware height support as unknown even if
the app gate matches or a getter returns JSON.

## Controlled next experiment

1. Read capabilities on the Ultra, Center and Surround Pro individually.
   Download each JSON before changing selection; share privately, not in
   public GitHub. Include an extra spare player if available.
2. On the Ultra, select a saved Home Theater profile and a different
   registered player in the Height pair preview panel. Download the
   offline proposal and original profile response. The lab proposes a
   fresh ID and adds role 13 to a copy; this is deliberately not the app
   POST payload and not a validated restoration procedure.
3. Establish a safe full-list save/restore test on disposable hardware,
   or capture the Ultimate's actual app transaction if available.
4. Only then attempt an isolated low-volume native audio-channel test
   with a confirmed recovery path. Confirm the three different layers:
   saved profile, live group_channel, and independent audio output
   (including timing and genuine height decoding). An accepted role or
   positive getter is not enough. Keep upmixing separate.

The new UI/API has simulated tests, and existing profile activation was
physically confirmed in both directions on Ultra firmware 5.2.836052
and Pro firmware 4.8.833748. New research probes and preview still need
physical validation.

## Physical capability reads — 2026-12-26

Ultra (5.2.836052) and two Pro units (4.8.833748), while ordinary multiroom
was active: eight of ten targeted getters returned JSON on all three;
both Bar EQGetChannels profile requests returned explicit Failed status.
The failure is for the exact requests, not a proof of absent height decoding.

| Observation | Ultra | Pro (both) |
| --- | --- | --- |
| wmrm_version / wmrm_sub_ver | 4.3 / 7 | 4.3 / 7 |
| wmrm_capability | 127 (0x7f) | 63 (0x3f) |
| audio_channel_config | 1.0 | 1.0 |
| leadtime / realtime_cache_limit | 800 / 800 | 800 / 800 |
| HDMI cache setting | 70 | 70 |
| optical cache setting | 70 | 800 |
| OutputDelay.EnableMicroDelay | true | true |
| OutputDelay.PerOutputDelay | false | false |
| OutputDelay range / step (us) | -1000000 to 1000000 / 100 | same |
| RC LevelMatch / TimeAlign advertised | yes / yes | absent |

Cache settings are reported configuration, not measured end-to-end delay.
Runtime HDMI cache was 0 on all three at capture; the Ultra additionally
reported optical runtime cache 0. No native height output was tested.

Follow-up static trace: the height receiver selection path (classes3.dex
0x4e5fe4, around instruction 435) excludes the leader, Bar and WiiM Sub,
then checks bit index 5 of wmrm_capability via the helper at 0x2a689c
(mask 0x20). Both tested Pro units satisfy this particular receiver gate,
which is distinct from the Ultimate-only leader UI gate. The same bit is
used for center and surround receiver selection. The meaning of the Ultra's
additional bit 6 (mask 0x40) is still unverified. It must not be interpreted
as Atmos or height decoding. An extra registered Pro with bit 5 set is a
reasonable receiver candidate for a future isolated test.

Additional app-traced getter: GetSyncPlayExtraDelay (0x2086a0). This is a
candidate for reading the reported synchronization delay; verify the
returned schema and units separately. No setter used.

Follow-up physical GET, same Ultra/Pro setup: SyncPlayExtraDelay returned
32.188 (Ultra), 8.000 (center Pro), 5.000 (surround Pro). The app passes
this numeric field to the sync-audio settings display with the `ms` unit
(classes3.dex 0x2a2860 → 0x4bfa84 → 0x2a2950). These are reported extra
synchronization delay settings, not measured acoustic timing differences.
`SetSyncPlayExtraDelay:` exists in the APK (0x2089e4); no write tested.

Follow-up Mini capability read (project Muzo_Mini, 4.6.833047): WMRM
4.3 / subversion 7, wmrm_capability 63 (0x3f), same receiver bit 5 as the
Pro. It was standalone at capture. Seven of the ten probes returned JSON;
GetAcousticCapability and both Bar EQ getters returned Failed. Leadtime
and realtime_cache_limit both 800; source-cache table reported 800 for
all listed sources, including HDMI (a generic field, not evidence of a
physical HDMI input). Receiver selection bit is present, but actual role
13 acceptance and audio output remain untested. No profile writes sent.

## Physical profile creation and height-role activation — 2026-12-26

The Mini accepted a no-op raw POST save, then a temporary ordinary saved
profile was added and removed. Readback of the restored original profile
list was byte-identical to the original capture. The temporary profile
was never activated.

On the Ultra, a new type-3 profile containing existing center (3),
surround pair (10) and the Mini (13) was saved by the traced full-list
POST. The original four profiles and current group ID were preserved in
readback. The existing-profile activation GET then returned OK and live
getSlaveList reported three slaves with group_type 3 and role codes
3, 10, 13 respectively. The Mini reported ordinary channel 0 and live
group_channel 13. All three member volumes were 2 at this capture; volume
preservation is not established by this test. This verifies both saved
and active topology on the tested firmware. It does NOT verify emitted
height audio, source decoding, actual channel separation, or sync.
The original-profile activation path was previously verified; Ultra
full-list deletion/restoration has not yet been tested. The research UI
continues to block experimental height writes pending further validation.


## Playback follow-up — 2026-12-26

Initial listening suggested height output, but repeated channel-isolation
listening showed surround left/right and top left/right playing together on
the corresponding side, including with TV passthrough. Plex reported direct
play of EAC3 5.1 + Atmos; WiiM Home displayed AC3. This does not establish
the actual HDMI payload format. A subsequent network capture showed identical
candidate data bodies in all 2,371 matched surround/height frames. See
[transport research](TRANSPORT_RESEARCH.md). Do not advertise independent
5.1.2 or Atmos decoding on Ultra on this evidence. Role-13 receiver membership
remains verified.

## v0.4.2 activation wrapper

Existing type-3 profiles containing role 13 may now be activated through the
lab only with both group control and the separate height-control flag enabled.
No profile creation, editing or role 11/12 activation is enabled. The current
profile ID and exact active member roles must match on readback. This is a
topology experiment, not evidence of independent height playback. The wrapper
is mock-tested; physical validation of this new UI path is pending.

## v0.4.3 profile creation wrapper

With the separate profile-write opt-in, an existing two-follower Home Theater
profile can be cloned with a registered role-13 receiver. A fresh dry run,
unique name, identity checks, pre-write backup, single fixed raw POST and
readback verification are required. The original list and current group ID
are preserved in the payload. This is not a firmware-atomic operation; no
automatic activation, restore, deletion or write retry is performed. New
wrapper hardware validation is pending.
