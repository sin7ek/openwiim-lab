# OpenWiiM Lab — project status

**Latest (2026-12-30):** V7.4 / Lab 0.13.5 fixture baseline and split low-latency A–D hardware runs complete; 16 full verified streams in A–D, C (64 ms nominal configured buffer sum) starvation-free, D (42.7 ms) digital verification with small virtual starvation and B first attempt native position discontinuity. V7.2 audible rotation reference remains separate; actual multichannel live input and acoustic latency still unverified. See [current research results](docs/PCM_RESEARCH_RESULTS.md) and [night soak](NIGHT_SOAK.md). Entries below preserve historical experiment conclusions; later dated results supersede earlier pending status.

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
- Operator's earlier OTA metadata tests against two documented/discovered service endpoints returned HTTP 200 but per-device `fwUid not config`, with no image/download URL. Prior app update-check and power-cycle capture showed DNS and TLS to the legacy cloud OTA host, but no image download. The older catalog endpoints also failed DNS resolution in the lab. Repeating these identical queries, app checks, reboot or generic OTA captures is not a useful next step. Static review of the owner-supplied decompiled Audio Pro app confirms the first eight UUID characters are the request's fwUid, while its ordinary About Device cloud check is gated to WiiM-family projects; the legacy A10 project name is not the WiiM Edition name. The app also calls the local read-only `getMvRemoteUpdateDeviceOtaInfo` when `ota_api_ver >= 3.0` and prefers the returned imgList over inferred component names. Backup request path uses the raw device firmware string. Recovered prior operator results: the local getter and GetUpdateServer already returned `unknown command`; status did not include ota_api_ver (security_version is a different field). Do not repeat these getters. Determine the actual legacy OTA workflow from the app's local check path and prior capture evidence, or request a vendor firmware image if not publicly available. No firmware download or emulation of Audio Pro code achieved yet.
- Keep the captures, original NUC archive, firmware binaries, app code and device-specific values private. No merge, replay, device write or flash in this review.

## Audio Pro diagnostic log and matched media evidence — 2026-12-27

- Operator supplied a private decoded A10 MkII diagnostic log and a standalone decoder. Independent rerun on the original authorized log reproduced the supplied result byte-for-byte (2,248,496 bytes, 23,248 newline delimiters, 99.9993% printable ASCII/text control bytes). Tested on one firmware/device capture only; not evidence that WiiM devices share the same diagnostic format. No raw or decoded logs, decoder/mask, credentials, device IDs or private addresses committed.
- The diagnostic log exposes plaintext internal WMRM login, update and playback_sync messages, sender/cache/encoder/decoder lifecycle and clock/ALSA diagnostics. Seven playback_sync messages observed (statuses 1, 7, 10, 13). Stream-server leadtime 800 and playback_sync leadtime 600 coexist in a normal session; they must not be conflated. The two initial play sync hosttime values are approximately 799 and 796 ms ahead of the internal millisecond log clock if interpreted as nanoseconds; later join/resume examples are approximately 123–124 ms ahead. One status 10 event is an outlier. Timing units/origin and status semantics remain hypotheses, not acoustic latency measurements.
- Correlated the private A10-to-Mini capture with diagnostic sender timestamps (first TCP media payload appears about 54–55 ms after sender start in both flows, using the observed timezone offset). First flow: server explicitly selects MP3, LAME encoder initializes, local decoder reports stereo 44.1 kHz/1152 samples, firstSend 473 bytes. Second flow: begins as PCM 48 kHz; sender starts with avail=100 and firstSend 4152 bytes, precisely matching the 100 PCM records before the compressed transition in the capture; input packaging then switches to MP3 and LAME initializes, decoder reports 48 kHz/1152 samples. The cached PCM prelude followed by MP3 is strongly supported. Exact wire body encoding/packetization, bitrate per receiver and acoustic sync remain to be verified; fixed-offset MPEG header checks did not consistently identify raw MP3 frames, so do not equate aggregate TCP rate with encoder bitrate. No media decoded.
- **Legacy OTA breakthrough:** a real device-initiated OTA request and response are visible in the diagnostic log, unlike the earlier app-oriented probes. The legacy device uses a project identifier rather than the app request's fwUid, and the actual image names are all_in_one_secure and mcu, for firmware 1.56.637743 and MCU 114 respectively. Server response code 0, newOta=no, empty imgList, a named download host present. No image URI or download obtained. This establishes the actual device-side schema and successful metadata check, not permission to guess download paths or a firmware image. Treat any embedded authentication material and identifiers as private; prefer a vendor-provided authorized package.
- Next: use the diagnostic log as a baseline for controlled owned-device experiments comparing the working A10-to-Mini MP3 path against the Arylic-to-Mini PCM failure and the already demonstrated NUC master. Obtain equivalent authorized receiver logs if possible. Test a genuine encoded MP3 sender path separately from earlier setting-only attempts; preserve the working PCM baseline. No firmware flash, external request, device mutation, hardware test or merge in this review.

## Cross-device diagnostic and PCM renderer differential — 2026-12-27

- Operator reports shared diagnostic decoding across A10, Arylic S50A, WiiM Mini, Pro and Ultra. The three supplied decoded WiiM gzip/tar archives open successfully and contain current and historical diagnostics. This review did not rerun the decoder against the three original encrypted files; keep all archives and decoder/mask private.
- Arylic diagnostic sender reports 44.1 kHz PCM and 6 MB cache, sync accuracy configuration 2000–15000 us, playback_sync leadtime 600. A10 comparison: 5 MB and 150–5000 us. These are configuration values, not measured acoustic alignment.
- Mini receiver has five PCM sessions where the first received packet explicitly reports 44100 Hz/stereo, followed by ALSA setup at 441000 Hz, period 22050 and buffer 88200. The dmix feedback reports a 192000 Hz configuration. Cache-empty messages follow renderer initialization by 117–210 ms in each of the five cases. In two further A10 sessions the first packet correctly reports 48000 Hz, PCM initialization reports 480000 Hz, then MP3 first decode reports 48000 Hz/1152 samples and ALSA reinitializes at 48000 Hz (period 2400, buffer 9600). In another A10 session the first decode and ALSA initialization are directly at 44100 Hz. These are internal requested/reported values, not a physical DAC rate measurement.
- Counted exactly 683 ALSA underrun log lines in the current Mini syslog: 680 between the five Arylic PCM first-packet markers and the first A10 MP3 session; 3 across the three subsequent A10 sessions. Cache empty/resumed: 76/73, all in the Arylic intervals. Counts are log lines, not unique incidents or rate-normalized session comparisons. Strong receiver-path differential, not proven root cause.
- Matched the Arylic-to-Mini capture with receiver log first-packet time (about 12 ms apart); contiguous TCP 26001 reassembly yields 1370 length-complete 4152-byte records (including the terminal length-complete record), all format bytes 22 44 ac 00. At offset +9 from the record magic the little-endian 16-bit rate is 44100, not 441000. A10-to-Mini second flow likewise matches its receiver log within about 11 ms; 100 initial PCM records carry 22 80 bb 00 (48000 Hz), followed by compressed records carrying 22 80 bb 01. First A10 flow is compressed 44.1 kHz. Mini receiver explicitly logs MP3 decoding at the expected sample rates, corroborating the earlier sender log. Do not divide the observed wire sample-rate field by ten; investigate the receiver PCM path/format interpretation and use a genuine MP3 path as independent baseline.
- Ultra current log shows two MP3 encoder selections, clients=1, channel_map=0x1, compress_bps 320 and stereo first decodes at 44100 Hz/1152 samples. sub_offload=0 appears four times. No role-13, independent height routing or LC3plus negotiation established by these stereo excerpts; current Center log has no corresponding explicit MP3 decoder/encoder-selection lines. No firmware image acquired.
- Next: use an owned spare Mini and the previously validated native MP3 reference experiment as a comparison (native, correctly encoded MP3 rather than changing a format flag on PCM). Obtain marker-aligned before/after captures and receiver syslog for equal-duration PCM and MP3 sessions, compare packet rate, underruns, cache and actual output. Keep the recovered native A31 PCM milestone intact; pursue independent sender identity/M4b separately. No live device changes, code changes, physical tests or branch merges in this review.

## A31 native encoder selection static follow-up — 2026-12-27

- Re-inspected the exact privately supplied A31 MIPS32 libwmrm.so (same SHA-256 as the existing config probe). Dynamic symbols include WMRMStreamMP3Encoder::Init/Encode, WMRMStreamInput::EnPackageMP3/EnPackagePCM/SetEncoder, WMRMStreamServer::SwitchEncoder. The ELF depends on libshine.so.3 and imports shine encoder initialization, interleaved encode, flush and close. A real native MP3 encoding implementation exists, not merely a format flag.
- Recovered earlier assembly sets compress_algrithom=mp3 before wmrm_sound_init; the observed live stream nevertheless remained PCM. Existing isolated config probe checks the config field at +156, with MP3=1 / PCM=0, and max_bitrate=320 at +128; it does not initialize a streaming session.
- Static MIPS instruction/GOT inspection identifies WMRMStreamServer::Start explicitly clearing the same global encoder selection field (+156) and passing the resulting value to WMRMStreamInput::SetEncoder; a separate branch can set value 2. This gives a concrete explanation for why the earlier pre-start config alone was insufficient, subject to runtime confirmation. SetEncoder sets the input instance's encoder and conditionally updates bitrate; _EnPackage has a real PCM/MP3 branch and can construct the native MP3 encoder. SwitchEncoder's nonzero path sets value 2, apparently the mono fallback (also see firmware log literal); do not blindly call it for stereo. No private binary patch or device mutation attempted.
- Next: preserve working PCM executable; trace the actual server Start/SetEncoder/encoder Init and first output on the NUC using an isolated experimental wrapper and a synthetic input. Verify the stereo encoder, correct MP3 metadata and 44.1/48 kHz on a dedicated Mini with receiver log before claiming compatibility. Prefer a reversible wrapper/in-process experiment over an on-disk firmware patch; do not change clock, header rate or identity simultaneously. No runtime execution in this review (local analysis environment lacks QEMU MIPS/toolchain).

## A31 MP3 experiment prepared — 2026-12-27

- Experimental branch [experiment/a31-native-mp3](https://github.com/sin7ek/openwiim-lab/tree/experiment/a31-native-mp3), `tools/a31-mp3-test.py`. Uses the existing recovered PCM assembly/virtual renderer, sets MP3 and 128/320 bitrate, suppresses the one statically identified stream-start encoder reset in an exact-hash-gated temporary library overlay, and reports global encoder mode at completion. The identical unmodified overlay is available with --control. Other fallback logic is untouched. No original library, device firmware, or working PCM executable is overwritten.
- Offline checks passed: exact original ELF hash, four-byte instruction replacement bounds, mismatched image refusal, generated assembly text, 12-second synthetic stereo diagnostic PCM size and both CLI prepare-only paths. No MIPS compiler/QEMU installed in the current analysis environment; build and audible hardware validation pending on owner NUC. Mode=1 alone is not proof of actual MP3 packets; correlate with TCP capture and receiver first-decode log. Test is opt-in, named private receiver, standalone/stopped/unmuted and low volume preflight; no profile or volume writes, bounded process execution. No merge or vendor binary upload.

## Additional research references / private firmware inventory

- [cvdlinden/wiim-httpapi](https://github.com/cvdlinden/wiim-httpapi) and [hosted OpenAPI documentation](https://cvdlinden.github.io/wiim-httpapi/): community work-in-progress HTTP endpoint catalog, interactive Swagger interface and local reverse proxy. Useful for comparing control API coverage; commands still require independent device validation. The README was reviewed; no installation or device requests performed.
- Owner supplied UP2STREAM PRO V3 MCU 0044 (2023-08-08, 933483 bytes) and V4 MCU 0047 (2025-11-27, 920051 bytes). Both have MCU2/UP2STREAM header signature, no ELF/SquashFS/gzip magic or plain WMRM/libwmrm/libshine strings found. Store privately as MCU research material, not established application/Linux firmware or WMRM library replacements. No flashing or binary publication.

## A31 native stereo MP3 master live NUC run — 2026-12-27

- Operator supplied console output from the experimental branch's 128-kbps run on the physical NUC with the owned WiiM Mini (WMRM 4.3). Build, preflight, own-identity callback, JoinGroupMaster response, receiver login, slave registration, TCP stream acceptance, and first send all observed. No recorded Pro handshake used.
- Runtime confirms WMRMStreamInput::_EnPackage to MP3 (1), native encoder Init channel=2 rate=44100, compress_disabled=0, compress_algrithom=mp3, compress_bps=128, firstSend=472 bytes. Local master decoder reports stereo 44100/1152 samples; local virtual renderer and FIFO operate. Encoder mode 1, PCM WRITE OK, master exit 0. This validates the experimental encoder reset suppression in a live session. Does not yet establish wire codec independently or audible output on the Mini.
- Three stamp-glitch diagnostics during playback and one shared-memory lock retry during teardown; clean exit nonetheless. Local renderer timing diagnostic is not acoustic timing. Existing worktree already existed; git worktree add reported that condition, but subsequent script built and ran successfully. No need to recreate the worktree.
- Outstanding: operator listening result and matching Mini receiver diagnostic log (first MP3 decode, ALSA setup, underrun/cache counts). If audible without interruption, preserve this experiment as a successful independent native stereo master milestone. Then measure and compare 320 kbps and receiver latency, without changing unrelated variables. No branch merge or raw private log publication.

- Operator reported no audible output on the Mini despite successful native encoder lifecycle. Receiver login volume was 16, while the master update advertised volume 5; synthetic input was -26 dBFS peak. These are possible audibility factors, not evidence that the speaker actually decoded the packets. Follow-up experiment (branch commit 7d0bc19): by operator request removed the 20% receiver preflight ceiling, default advertised master volume now matches the receiver's current manually selected volume (explicit override available), selectable bounded diagnostic tone level (-26/-18/-12 dBFS), and an in-session read-only receiver status/volume/mute poll. Device identity, standalone/stopped and unmuted checks retained; no direct volume API writes. Offline syntax, generated assembly and PCM amplitude tests plus mocked 35% preflight passed. NUC rebuild, receiver playback and receiver-side diagnostic validation pending. If still silent, retrieve receiver logs before further changes.

## Milestone: audible independent A31 MP3 master on WiiM Mini — 2026-12-27

- Operator confirmed an audible, clear diagnostic tone at an acceptable playback volume on the physical WiiM Mini after running the updated native A31 MP3 experiment with the higher test tone and receiver-selected advertised volume. Combined with the preceding native encoder, standalone join, clock, stream and write logs, this establishes the first operator-confirmed audible native MP3 playback using the independent QEMU A31 master, not the recorded-Pro-handshake path.
- Listening validation only: no objective channel separation, continuous playback duration, dropout count, receiver-side codec log, exact physical level, drift or cross-device synchronization measured yet. Updated run console/log not yet supplied; the recommended invocation was 44.1 kHz stereo / 128 kbps. Do not attribute the previous silence exclusively to either amplitude or group volume, since both changed. Preserve experiment branch and original PCM baseline; no merge.
- Next: collect updated console and receiver syslog; reproduce at 320 kbps with the same tone and manual volume, then 48 kHz and two independently controlled receivers. Use matched session captures and measure actual acoustic alignment before claiming surround suitability.
- Operator listening reference: WiiM Mini (Buiten) volume 50%, configured line-out level 500 mVrms, Fosi V3 stereo volume knob approximately 50%; diagnostic tone audible at a comfortable level. These are reported control settings, not measured electrical/acoustic output or calibrated SPL. Retain them for the next comparison.
- Sample-rate follow-up prepared on experiment branch commit 82378c4: `--sample-rate` supports 44100/48000, changing PCM generation length/rate, WMRM input initialization, bytes-per-second write pacing and virtual renderer clock together while preserving default 44100. Offline tests passed for both rates and 128/320 bitrate configuration, PCM duration and generated source. No MIPS build or hardware result yet. Compare 44100/320 to successful 44100/128, then 48000/320 with unchanged gain settings; preserve prior experiment baseline.
- Operator reports audible playback works at 320 kbps with both 44.1 kHz and 48 kHz on the Mini, but audible glitches remain (which configuration(s), frequency and severity not yet distinguished). Do not mark realtime stability or surround suitability as passed. Next isolate bitrate/sample-rate dependencies, compare 48 kHz/128 and 44.1 kHz/128 against 320 at unchanged gain, correlate sender timestamp glitches, receiver decode/ALSA/cache diagnostics and TCP capture. No new code/firmware changes or raw private log publication.
- Matched operator console logs for 320 kbps confirm encoder/local decoder stereo at 44100 and 48000, first sends 1100 and 1016 bytes respectively, receiver API vol=50/mute=0/status=stop (status is not reliable proof of playback during slave session), mode 1/PCM WRITE OK/exit 0 in both. Counted 0 versus 12 `Stamp Glitch Detect` lines at 44.1/48 kHz; 48-kHz final event delay=0, field semantics not established. These are sender diagnostics, not acoustic glitch counts. Shared-memory lock warnings occurred in both. Added optional `--pacing absolute` (branch commit 0b5d797) deadline pacing from accumulated accepted PCM sample count and monotonic clock instead of sleeping the nominal duration after every write. Relative mode stays default. Both assembly paths and simulated C clock tests passed at 44.1/48 kHz; MIPS build/live validation pending. A/B at 48 kHz/320 unchanged gain; compare against current log, then acquire receiver log if glitches persist. No firmware changes beyond existing temporary overlay or merge.
- Absolute pacing live 48 kHz/320 run supplied: encoder/local decode correct, first send 1016, mode/write PASS and exit 0. First-write-to-deinit monotonic interval improved from 14.428 s (relative) to 14.007 s (absolute) for 12 s PCM plus 2 s drain, but `Stamp Glitch Detect` count increased from 12 to 20; delay=0 lines from 1 to 3. No audible stability improvement established. Retain relative default. Static MIPS ELF cross-reference of the diagnostic string at 0x26fc4 via code address 0x1aad0 locates the diagnostic in WMRMRender::GetAudioFrame (not StreamSender). The NUC log therefore concerns the local renderer path and is not direct evidence of Mini underruns or wire packet timing. Need fresh Mini syslog for the 19:47–19:52 tests and aligned packet capture if needed; avoid blind timing changes. Exact physical glitches by run still require operator confirmation. No merge or raw log publication.
## Receiver-side differential from fresh Mini diagnostic — 2026-12-27

- Fresh encrypted Mini archive (662427 bytes) independently decoded using the previously independently validated A10-derived repeating mask; valid gzip CRC, syslog 4209956 bytes. Compared the three actual NUC runs matching receiver first-packet timestamps with +1 hour wall-clock offset. No raw log, mask or device identifiers published.
- 44.1 kHz/320 relative receiver: first MP3 decode 44100/stereo/1152, ALSA 44100, zero ALSA underrun lines, zero WMRMSyncLost, one WMRMSyncReady and one cache-empty message near input end. 48 kHz/320 relative: first decode and ALSA 48000, zero underruns, two WMRMSyncLost offsets -2604/-3150, one cache-empty near input end. 48 kHz/320 absolute: first decode and ALSA 48000, zero underruns, three WMRMSyncLost offsets -2391/-4728/-7341, one WMRMSyncReady and one cache-empty near input end. No factor-of-ten PCM anomaly in these MP3 runs. Other intervening receiver runs show same 48/44.1 differential but operator configuration unknown. Earlier 44.1/128 sessions did have occasional sync loss; do not claim perfect stability.
- The 48 kHz offset trend is consistent with an ongoing clock/timestamp discrepancy, not an observed repeated receiver ALSA underrun or cache starvation. Offset units not yet verified (240 threshold is consistent with 5 ms at 48k if samples). The prior sender diagnostic was local renderer-side. Next: capture matched 44.1/48 kHz TCP media and clock flows at 320 kbps with relative pacing and identical gain; compare record PTS steps versus packet/sample counts and clock fit. Retain relative default and preserve working baseline. No code change or branch merge in this review.
## Matched A31 native MP3 packet timing and alternative firmware references — 2026-12-27

- Fresh private Ethernet PCAP contains two complete TCP 26001 media directions, no reassembly gaps, 459 and 500 MP3 media records plus 167/177 56-byte metadata-only records. Format 22 44 ac 01 / 22 80 bb 01; media sequence at +12 increases by 1, sample-position candidate +16 by 1152 throughout both flows (11.9902/12.000 s encoded duration). No missing media sequence numbers. No music decoded or media published.
- Metadata candidate sample position (+24, u64 LE) and monotonic nanoseconds (+32, u64 LE): aligned residual (timestamp elapsed minus sample elapsed at advertised rate) last -0.285 ms in 44.1 kHz vs +247.302 ms at 48 kHz, all unique nonzero-time pairs. Metadata-only records replicate discrepancy (+247.584 ms relative to first such record at 48 kHz). Media arrival spans 12.231/12.332 s respectively; arrival span alone is not PTS. Candidate clock service has 79 matched 32-byte exchanges each, median capture RTT ~0.481/0.488 ms, midpoint-corrected endpoint-clock offset median changes -3.514/-2.852 ms (first/last ten; symmetric RTT assumption). Thus clock/sample metadata generation is the priority, not raw MP3 sample count, network gaps or a simple clock service drift explanation; exact fields/semantics and patch not yet validated. Inspect the A31 local renderer/time mapping that generates the metadata before altering it.
- Vendor forum references: https://forum.arylic.com/t/repacked-firmware-update-for-a31-module-with-web-ui-fixes/5186 — base 4.6.415145 from 2022 and repack 4.6.415156 (2024-08-16); author says vendor binaries could not be rebuilt, so newer version numbering alone is not evidence of updated WMRM. Compare extracted libwmrm.so hash if obtained. Page 2 https://forum.arylic.com/t/repacked-firmware-update-for-a31-module-with-web-ui-fixes/5186?page=2 post 31/33 links to older generic recovery firmware with I2S master mode, Drive title a31imuzobox_rakoit_new_20210929_all_burning.zip, https://drive.google.com/file/d/12o5AqKYaSOG1GQy18Fkne4KlfDUdmK8w/view . Potentially different core library, content not downloaded/verified. Avoid live flashing; compare offline only.
- Rakoit OEM page https://www.rakoit.com/product/wifi-module-a31/ has no public firmware download observed; community references https://github.com/Jan21493/Linkplay/blob/main/download-firmware.md (firmware inventory) and https://github.com/hn/linkplay-a31 (OpenWrt replacement, not established native WMRM). No additional firmware acquired or code changes in this review.

### 0.8.5 local controls

- Device volume/mute and ordinary live grouping use fixed, identity-checked local API requests with readback. No tests may run concurrently with control writes.
- Modern join and 4410 marker verified on owner Mini (30 seconds); 48 kHz / 120 s and acoustic continuity remain pending.
- No default diagnostic volume ceiling; set listening level manually or use the new receiver slider before starting.

### Experimental multi-pair master (0.9.0)

One A31 instance, per-peer PCM fixture substitution, 48 kHz shared timeline, logical height pair 13. Offline verification only until live hardware run. Per-receiver capture and SHA-256 checks separate payload correctness from shared-clock and physical sync claims. No native profile change or automatic group cleanup.


### V4 (0.10.0, hardware experimental)
V3.0.1 completed both 120-second four-peer PCM tests; all routed payload
hashes matched and the common metadata timestamps differed by at most
0.101 ms in the continuous run, 0 ms in the sequence run. No physical
output sync has been measured. Center syslog acquisition failed on both
long tests. V4 keeps the native transport and adds bounded raw/WAV/FLAC/FIFO
input and eight independent gain/delay controls. Playback state does not
block a confirmed standalone join. Hardware test of V4 is pending.

### V4.1 / Lab 0.10.1

Matrix implemented in host DSP; default UI theater preset moves LFE from the Center
pair to both front channels with 0.5 coefficients and duplicates C. Reference mode
unchanged. Independent eight-second diagnostic sample verification and retryable
receiver log acquisition are offline tested; physical playback and subwoofer behavior
still require a hardware run and acoustic verification. Later syslogs remain separate.

### Experimental V5 long-run diagnostics (0.11.0)

Update the Lab (main) and Master (`experiment/master-v2`) in System & updates before starting a test. In Audio tests, choose V5, all desired distinct pairs, 48 kHz PCM and 120 s for a smoke test, then 600/1800/3600 s. Select the home-theater matrix for LFE on the fronts and mono center. V5 only accepts generated periodic diagnostics with zero per-channel delay; V4.1 remains the reference for short external-source tests. Check volume manually. Do not update either checkout or restart the Lab during a test.

V5 uses one 8 s fixture with continuous native sample numbering, not repeated join/disconnect cycles. For a 60-minute four-peer run reserve about 6 GiB free on the NUC. Each peer capture is written locally and verified sequentially; no full-size evidence ZIP is created for V5. Use **Download compact ZIP** after the run. The summary contains sender and wire statistics, payload hashes, status and syslog-analysis results, but no raw receiver archives or PCAPs. Local IPs/device names are present. Original files remain available individually. Raw syslogs may rotate; matched log sessions and acoustic sync are not established by payload verification. The streaming verifier checks every PCM record, while cross-peer capture timestamps and candidate metadata are sampled every 64 records/buckets. A 60-second status poll records group and player status without making playback decisions. First prove a short V5 run on hardware before the hour soak. Permanent live service and receiver reconnect/recovery are subsequent milestones.

### Experimental V6 (0.12.0)

V6 introduces bounded external 8-channel PCM and the long-run verifier.
Producer input and TCP ACKs remain distinct from receiver playback;
no hardware result or mixed Android/WiiM synchrony claimed. V5 confirmed as
the owner's digital test baseline; no private logs or captures committed.


### V6 external source milestone / V7 pilot

A 120-second four-peer V6 live FIFO run completed 5,760,000 frames per
receiver with all four full payload hashes matching, no missing bytes, no
logged receiver underruns/XRUN/sync-lost lines in the matching-time sessions,
zero virtual unserved frames and zero sender stamp glitches. Sampled common
candidate timestamp differences were zero across all six pair combinations.
The actual acoustic timing, hardware latency and discrete LFE remain open.
No captures or device-specific data published.

V7 adds selectable input prebuffer, direct explicit ALSA/PipeWire capture,
automatic separately paced fixture and host source delivery/lead diagnostics.
The 8192-frame native virtual queue and V6 PCM path remain unchanged.
The session stays bounded to an hour. Source clock servo/ASRC, continuous
operation with rollover, recovery, physical output calibration and Rust node
integration remain future milestones. LC3plus HR 2.5/5/10 ms benchmark is
offline only; actual WiiM PCM does not use this codec.


### V7.1 independent buffer sweep — 2026-12-29

Owner-provided four-peer 120 s paced fixture summaries at 32, 16 and
8 input blocks report complete matching payload hashes and zero sampled
unserved frames or receiver-log underrun/XRUN/sync-lost lines. With 8
blocks the observed input prebuffer was 8192 frames (170.7 ms nominal),
sender completion residual 3.786 ms, and max accepted input residual
3.632 ms; all six common candidate timestamp comparisons were zero.
Network record-availability interval reached 121.55 ms on one peer,
with no missing PCM bytes. This is not a measurement of physical audio
latency or synchronization. No private captures or identities published.

V7.1 exposes smaller input-prebuffer settings (1/2/4 blocks) and
independent virtual renderer capacities (2048/4096/8192 frames).
The existing V7.0 default and earlier engines remain unchanged.
Run a one-variable sweep and a long soak before using any new smaller
setting. Real capture, clock correction, persistent rollover, Rust
receiver integration and physical latency measurement remain open.


### V7.2 live stereo listening rotation — verified milestone (2026-12-29)

Two owner-operated 120-second sessions using live local player PCM via an
explicit PulseAudio monitor completed on four modern WiiM receivers.
Both used 48 kHz stereo S16LE, wire marker 4800, the unity-front/mono-center
listening matrix, zero channel gains/delays, -18 dB source trim, 2 s
receiver-pair slots, 4 input blocks (4096 frames) and an 8192-frame
virtual renderer queue. Each session transmitted 5,760,000 frames per
receiver, with all four full wire payload hashes matching and 59
sample-domain handoffs, no clipping, no ring backpressure, no sampled
virtual unserved frames or sender stamp glitches. Sampled common candidate
metadata timestamp deltas were zero for all six receiver comparisons.
Available receiver log sessions around the runs reported 48 kHz format
and no underrun, XRUN or sync-lost lines. A final cache-empty line occurred
at normal session closure.

The second successful session used 35% initial receiver volume; the
owner explicitly confirmed continuous audible playback across the
different speakers with no perceived gaps. Max accepted-sample residual
was 4.504 ms, max host read completion gap 59.740 ms and worst observed
record availability interval 69.563 ms. These are host/wire metrics,
not an acoustic delay measurement. This is a subjective listening pass,
not measured sample-aligned DAC output or lip-sync.

The initial monitor-open error was fixed by setting the Lab system
service's PULSE_SERVER to the same user's existing local PulseAudio
Unix socket. No change to PCM, matrix or buffer sizes was necessary.
Preserve the 4-block/8192-frame configuration as the live-radio baseline.
The subsequent individual-channel rotation and V7.3 implementation are
recorded below.
No private device identities, audio, packet captures or raw logs committed.

### V7.2 individual-channel rotation — verified digital milestone (2026-12-29)

The next owner-provided 120 s summary reports completed playback with the same
4-block/8192-frame buffers, 48 kHz PCM, -18 dB source trim, 35% receiver
volume and 1-second slots. All four full wire payload hashes matched
(5,760,000 frames / 23,040,000 PCM bytes per receiver); 119 handoffs across
FL, FR, C, SL, SR, HL, HR; zero clipping, ring backpressure, virtual unserved
frames and sender stamp glitches. Sampled common candidate metadata time
deltas were 0 ms across all six pairs. Center uses only the left output.
Maximum accepted-sample timing residual: 6.272 ms; max host read completion
gap: 59.966 ms; an outlier of 337.118 ms in TCP record availability at the
surround pair is retained for investigation. Matching-time receiver log
sessions reported no underrun/XRUN/sync-loss lines; final cache-empty at
closure. Earlier pair rotation was subjectively confirmed gapless; this
individual run is a digital verification result, not a measured acoustic pass.

See [consolidated PCM research results](docs/PCM_RESEARCH_RESULTS.md).

### V7.3 / Lab 0.13.3 — overnight buffer sweep and 8-channel input

Implemented: a localhost-authenticated six-phase CLI scheduler, per-run full
wire verification, compact aggregate ZIP and CSV, an explicit initial
5% volume ceiling with sampled runtime monitoring, and an eight-channel
Pulse monitor backend with strict advertised channel map. The actual
virtual Pulse graph and six-hour hardware run remain untested. This is
six separate one-hour sessions (plus analysis and joins), not one
uninterrupted session. User can choose a first live-stereo rotation phase and
a common eight-channel fixture or monitor for the remaining phases.
Offline Master suite (46 tests), Lab and focused scheduler tests, and
mock-DOM UI tests passed. No claims of physical receiver verification for
V7.3, acoustic latency, automatic reconnect or WMRM 4.3 implementation.
See [night soak](NIGHT_SOAK.md) for reproduction. Stay on the verified
V7.2 buffer reference until a like-for-like soak supplies evidence.

### V7.4 / Lab 0.13.5 — hardware fixture soak and next diagnostic milestone (2026-12-30)

Six-hour baseline: all 24 full streams verified, zero virtual starvation.
Split four-hour A–D: all 16 successful-hour streams verified; B's first
attempt failed closed after a shared one-block position jump, retry passed.
C (1/2048) is the smallest tested starvation-free one-hour fixture setting;
D (1/1024) verified all PCM bytes but had four virtual empty events and 232
unserved frames. Sampled metadata timestamp deltas remained zero. Mini log
coverage was plausible for all four successful hours; other receivers lacked
unique matching hour sessions, and Center archives exceeded the unzip bound.
The configured buffer sum is not the measured end-to-end latency. The
observed published-source-to-TCP lead is another relevant metric to study.
See [consolidated research](docs/PCM_RESEARCH_RESULTS.md) for measurements and
limitations. No software default changed or raw evidence published.
