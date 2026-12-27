# Arylic A31 firmware research — 2026-12-27

## Inputs and provenance

The owner supplied three firmware archives for offline inspection:
two MCU2 images labelled S50/S50A, MCU release 0035 (2022-05-06),
and `a31rakoit_new_4.6.415145_20220427_all_burning.rar`. The latter
version/date agrees with the legacy hardware HTTP status metadata.
The two MCU images are not identical (495507 and 495715 bytes).
The archive provenance is owner-supplied, not independently authenticated
as an official signed release or verified against the running device.

The RAR5 archive contains an all-burning image (11252639 bytes).
Offline uImage header and payload CRC checks verified two Linux kernel
images and two Wiimu Rootfs images:

| uImage header offset (decimal) | Payload | Payload bytes | Header/data CRC |
| ---: | --- | ---: | --- |
| 327680 | Linux kernel | 1180157 | both pass |
| 1507901 | Wiimu Rootfs | 905216 | both pass |
| 2424832 | Linux kernel | 1966879 | both pass |
| 4391775 | Wiimu Rootfs | 6860800 | both pass |

One earlier MT7688-labelled U-Boot candidate did not pass its data CRC;
it is not classified as verified. CRC verification only establishes
internal consistency, not authenticity. The root filesystems are
SquashFS 4.0, XZ-compressed, with 296 and 615 inodes. They were read
offline with bounded parsing, not mounted or executed.

## Native WMRM components

The larger rootfs contains:

| Path | Size / finding |
| --- | --- |
| /system/workdir/lib/libwmrm.so | 195664 bytes, MIPS32r2 LE ELF |
| /system/workdir/bin/wmrmplayer | 61580 bytes, MIPS32r2 LE ELF |
| /system/workdir/lib/libwmutils.so | WMRM DES wrapper exports |
| /system/workdir/lib/libmvmsg.so | messaging component |

The stripped native library retains dynamic symbols. Relevant exports
include `wmrm_init`, `wmrm_config`, `wmrm_join_group`,
`wmrm_leave_group`, `wmrm_get_slave_list`, `wmrm_send_command`,
`wmrm_sound_init`, `wmrm_sound_write`, `wmrm_sound_control` and
`wmrm_sound_get_delay`. The player depends on libwmrm, libcrypto and
libmvmsg. These findings do not establish an available or licensed SDK.

## Cipher evidence (legacy firmware)

libwmrm exports `wm_des_encode3` and `wm_des_decode3` and imports
`DES_ecb3_encrypt`, `DES_set_key_unchecked` and `SHA256`.
libwmutils also exports the two DES wrappers and imports the DES routines.
Static ELF symbol and MIPS GOT/call-instruction inspection found call
references in the following named WMRM TCP methods:

| Method | Called wrapper |
| --- | --- |
| WMRMCommandServerTCP::SendMsg | wm_des_encode3 |
| WMRMCommandClientTCP::SendMsg | wm_des_encode3 |
| WMRMCommandServerTCP::RecvMsg | wm_des_decode3 |
| WMRMCommandClientTCP::RecvMsg | wm_des_decode3 |

Both wrappers have call references to DES key schedule initialization
and DES_ecb3_encrypt. Thus there is direct static evidence for Triple
DES ECB in the legacy native WMRM TCP command layer, not merely an
unrelated crypto dependency or APK string hit. This is compatible
with the eight-byte-aligned similarities and differences in the
controlled capture matrix and the legacy interoperability capture.

No ciphertext has been decrypted, no key material extracted, and no
authentication or record format identified. Static analysis does not
prove that every observed record follows this path, that the methods
handle the captured TCP 25012 stream in every state, that current WiiM
firmware shares the same cipher or configuration, or that a native
software master can register an independent identity.

## Next steps

- Complete the normal Arylic hardware name A/B/A capture and verify
  the receiver state and reference WMRM version.
- Compare legacy and modern record boundaries, stable fields and
  name-dependent spans using the existing offline analyzers.
- Map documented SDK/API and native command structure evidence, and
  ask the vendor for supported master identity and sender interfaces.
- Keep independent identity, actual playback via the legacy master,
  multi-receiver streams, teardown and measured sync open.

This is a documentation-only change. No firmware or extracted binary,
raw captures, device identifiers, keys, or sender code are committed.
No device access, flashing, or live replay was performed.
