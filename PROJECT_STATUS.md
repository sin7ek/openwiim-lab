# OpenWiiM Lab — project status

- Independent synthetic loopback clock client: three valid replies and
  clean master exit; client close logged an error. No physical device sync
  implied. Optional own-identity read-only app discovery status probe
  added to the existing temporary mDNS tool; app visibility not yet
  tested. Five focused identity tests pass.

- Own OpenSurround-Lab identity visibly listed among physical players in
  the owner's Windows WiiM Home screenshot after the read-only SOAP
  discovery getter was added. Android, selection, actual control,
  grouping and playback unverified; separate from native WMRM emulation.

## Multiroom continuation — 2026-12-27

- Preserve the physically audible **native PCM** milestone on the Arylic S50 Pro receiver using the original A31 WMRM 4.2 library, QEMU MIPS user-mode, independent master identity, and virtual-clock/native FIFO bridge. Reproduction notes: [first native PCM playback](docs/FIRST_NATIVE_PCM_PLAYBACK.md) and [recovered source](research/native-pcm-milestone/README.md). Audible playback on the newer Mini through this sender was not established.
- Owner reports that changing group leadtime to 800 did not resolve the fault, and normal Arylic-hardware-to-Mini playback also fails. Do not treat this as a synthetic-master-only or proven leadtime issue.
- Fresh offline TCP 26001 reassembly of three owner-supplied Ethernet captures found no payload sequence gaps or overlaps in the analyzed media directions. The normal Arylic-to-A10 and Arylic-to-Mini captures contain only 4152-byte media records, format bytes `22 44 ac 00` (2982 and 1369 complete marker-bounded records respectively). The newer A10-to-Mini capture contains two distinct flows: (1) 2238 complete marker-bounded variable-length records with format `22 44 ac 01`, 256.3 kbit/s over the observed TCP data interval; (2) exactly 100 4152-byte records with `22 80 bb 00` followed immediately by 1114 variable-length records with `22 80 bb 01`. The two-byte little-endian lengths match all measured marker-to-marker distances. This strongly suggests a PCM-to-compressed transition at 48 kHz in the second flow; exact compressed codec and cause of switching remain unverified. These counts exclude the final marker-unbounded record of each flow. No media decoded, no sync measurement and no physical test performed in this review.
- Active firmware objective: acquire the **legacy Audio Pro A10 MkII** Amlogic A113 firmware (1.56.637743, MCU 114, WMRM 4.2), preferably a lawful vendor image, to inspect its native WMRM implementation offline and evaluate isolated execution on the NUC. Do not confuse this with the newer WiiM Edition or flash a speaker.
- Operator's earlier OTA metadata tests against two documented/discovered service endpoints returned HTTP 200 but per-device `fwUid not config`, with no image/download URL. Repeating these identical queries is not a useful next step. Static review of the owner-supplied decompiled Audio Pro app confirms the first eight UUID characters are the request's fwUid, while its ordinary About Device cloud check is gated to WiiM-family projects; the legacy A10 project name is not the WiiM Edition name. The app also calls the local read-only `getMvRemoteUpdateDeviceOtaInfo` when `ota_api_ver >= 3.0` and prefers the returned imgList over inferred component names. Backup request path uses the raw device firmware string. Recovered prior operator results: the local getter and GetUpdateServer already returned `unknown command`; status did not include ota_api_ver (security_version is a different field). Do not repeat these getters. Determine the actual legacy OTA workflow from the app's local check path and prior capture evidence, or request a vendor firmware image if not publicly available. No firmware download or emulation of Audio Pro code achieved yet.
- Keep the captures, original NUC archive, firmware binaries, app code and device-specific values private. No merge, replay, device write or flash in this review.
