# WiiM owner telemetry — observations (2026-12-27)

Source: owner-exported Access My Data JSON pages, December 1–27, 2026. All 1,883 records across three receivers were present and unique within each device export (594 + 639 + 650). Raw telemetry, identifiers, private addresses and SSIDs are not published.

## Native PCM receiver comparison

The Mini used for the OpenSurround PCM experiment reported zero slave underruns in three hourly snapshots preceding the experiment. At 16:46 CET on December 27 the receiver reported 254 cumulative underruns under `Slave` and `playTime.Slave=186`. Signal strength was stable near -51 dBm, SNR 35 dB, and no increment in disconnect or ping-failure counters was observed. This is correlated with the experimental time window, not a proof of which run or codec caused each underrun. Earlier in the export, 17 slave underruns were observed on December 26. The report cadence is approximately hourly; counter values repeat and should not be summed across snapshots. The Arylic WMRM 4.2 audible playback milestone was verified separately.

## Ultra home theater channel mapping — retrospective corroboration

This is not a new role discovery. The APK mapping of role 13 to a stereo height pair, the successful saved-profile write and live activation on December 26, and the subsequent negative independent-height playback tests were already documented in [extended channel research](EXTENDED_CHANNELS.md), [transport research](TRANSPORT_RESEARCH.md) and [SDK research](SDK_RESEARCH.md). The cloud telemetry independently corroborates those earlier live observations across many snapshots. In the previous transport experiment, 2,371 matched surround/height candidate data bodies were identical; discrete height playback on tested Ultra firmware remains unverified.

The Ultra export contains 650 records, including 638 systemState, 8 bootup, 3 exception and 1 OTA. 512 snapshots report a master role, 124 standalone and 2 slave.

488 master snapshots have `group_type=3`, with these observed mappings:

| Receiver role from owner configuration | channel | group_channel |
|---|---:|---:|
| Center | 3 | 3 |
| Surround stereo pair | 0 | 10 |
| Height-pair-assigned stereo receiver (profile role, not verified discrete playback) | 0 | 13 |

The extra receiver alternates between two physical Mini receivers in the owner's experiments. The role assignment is supported by the owner configuration and repeated group snapshots, not a decoded protocol enum. In the 488 home-theater snapshots, 193 have `surround=0` and 295 have `surround=1`; the channel assignments remain stable. Both states occur while playing or stopped, so the exact meaning of this flag is not established.

Other observed group types: 0 (16 snapshots), 1 (3), -1 (5). In a mixed group containing a WMRM 4.2 receiver, group_type=-1 and group_channel is absent. This is correlation, not an established compatibility rule.

Next: compare these fields with profile APIs and controlled configuration changes; do not infer height, subwoofer or other channel IDs from the three observations. Additional receiver channel 13 is not evidence of discrete Atmos/height playback.

## Other useful telemetry

- `underrunCount.list` on the Ultra includes HDMI and SpotifyConnect. Reported cumulative values must be compared within boot intervals.
- `signalLockState` includes lock/unlock time, period and flip count.
- `EQHeadroom` includes two EQ max-gain levels, gain, mode, volume attenuation.
- `alsaReopen` is an empty array in all 638 reports.
- OTA record on December 1 documents old firmware 5.2.833832, new 5.2.836052, silent update, downloadTime 39 and upgradeTime 87. No download URL or payload appears in that record.
- All three exports show periodic `silenceReboot` events, but the reason is not yet established.

These observations are for research. No raw telemetry or firmware is included.
