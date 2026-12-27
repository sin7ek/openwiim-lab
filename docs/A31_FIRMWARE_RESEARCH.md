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

## Native library emulation milestone

On the owner's x86-64 Debian NUC, QEMU 10.0.13 MIPS little-endian
user-mode emulation ran the original BusyBox/uClibc image in an
unprivileged bubblewrap sandbox with separate network, IPC and other
namespaces, a read-only guest filesystem and temporary runtime space.
An independently compiled MIPS o32 version probe called
`wmrm_get_version()` and printed 4.2 (exit 0).

Static analysis of the legacy player showed a 44-byte initialization
argument containing nine callback pointers (audio lifecycle, device
info, local IP, notification), plus two further words. The new
private initialization probe uses fail-fast callbacks and acknowledges
only the observed initial notification shape (event zero, null data;
semantics not decoded). The native library required explicit pthread,
rt, dl, libc and legacy libcrypto dependencies in the probe.

The observed successful offline run logged WMRMMaster::Init enter and
leave, WMRMCommander::Start enter and leave, TCP clock server running,
a non-null initialization result (WMRM INIT OK), and clock/commander
stop messages; process exit status 0. A separate local IPC server bind
failed, so this is not a complete healthy service. Static strings show
an expected Unix socket under /var/run, absent from the minimal
sandbox. That is a candidate explanation pending a bind trace and
an isolated runtime-directory retest.

No receiver was connected; no live handshake, audio or identity
registration occurred. Next: verify offline socket binds/listens
with a short bounded hold and private writable runtime directory;
then establish callback ABI and supported independent identity.
Probe scripts and vendor binaries remain private; this update is
documentation only.

## Offline listener verification

A five-second bounded hold with an isolated writable `/var/run` and
QEMU syscall tracing verified successful bind/listen on TCP 24012 and
25012 (backlog 16), bind on UDP 27002, and bind/listen on the local
Unix IPC socket (backlog 5). Internal IPC processed an `ignore` message
on shutdown and TCP accept calls were observed during internal teardown.
Exit 0. No TCP 26001/UDP 26002 media listener observed in this run;
media negotiation remains open. No external receiver, handshake or
audio was sent; the network namespace remained isolated. The raw
trace remains private. Next: independent loopback client tests and
callback ABI validation before any physical receiver test.

## Independent loopback clock client

The owner ran a native Python client in the same isolated namespace as
WMRM. Three newly generated 32-byte clock requests returned valid
sequence, type and timestamp echoes with nonzero server timestamp.
Round trips 6.971, 0.345 and 0.449 ms; master exited 0. A receive/send
error was logged when the client closed; shutdown completed. This is
loopback protocol validation, not acoustic latency or drift measurement.
No external device was contacted.
