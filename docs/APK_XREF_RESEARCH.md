# Static APK method-reference research — 2026-12-27

Goal: distinguish phone-side group control from the native player-to-player
WMRM control/media transport. This is static analysis of the owner's WiiM Home
3.6.15.261208 XAPK, already used in the lab. No copyrighted APK, method bodies,
secret values or device identifiers distributed; no execution or network probe.

## Reproduce

```bash
python3 -m openwiim_lab.dex_xref /path/to/WiiM-Home.xapk \
  > evidence/apk-xref.json
```

The standard-library scanner uses bounded ZIP handling from the protocol
analyzer and resolves DEX class/method/prototype tables, class data and
instruction-boundary string/invocation references. It handles standard
DEX 035/037/038/039, instruction widths and inline switch/array payloads.
It searches exact method identities across DEX files and records short
reference paths (up to three invocation edges including the terminal
API invocation). Fixed numeric constants are checked against the six
observed WMRM ports. Output contains symbols, categories and statistics,
not arbitrary string values or code. Keep local reports private as
appropriate. References are based on the Android Open Source Project
[DEX file format](https://source.android.com/docs/core/runtime/dex-format)
and [Dalvik bytecode](https://source.android.com/docs/core/runtime/dalvik-bytecode).

This is not a decompiler, dynamic call graph or dataflow analysis:
it does not resolve virtual dispatch or reflection, callback registrations,
JNI code, dynamically computed values, or branch conditions. Obfuscated
or merged methods can contain unrelated branches. A reference path is
not proof that any specific data travels along it.

## Measured result

| Metric | Count |
| --- | ---: |
| DEX files scanned | 4 |
| Defined methods | 211,091 |
| Code-bearing methods | 203,006 |
| Distinct caller–target reference edges | 597,845 |
| Native declarations | 584 |
| Unparsed code methods reported | 0 |
| Methods with fixed group/WMRM string indicators | 56 |
| Group-indicator methods with direct selected crypto calls | 0 |
| Group-indicator methods with a selected crypto path within three edges | 1 |
| Group-indicator methods with a selected transport path within three edges | 46 |
| Group-indicator methods with an OkHttp path | 45 |
| Group-indicator methods with JNI declaration references in searched neighborhood | 2 |
| Group roots whose neighborhood was truncated | 0 |
| Method-level numeric constants equal to 18004/18008/24012/25012/26001/26002 | 0 |

Six join-indicator methods, 50 group-control-indicator methods and two
WMRM-indicator methods (overlapping categories). These are selected by
literal references, including log/UI strings, not necessarily
implementations of group operations.

### Group manager routes to HTTP

A two-invocation path from the explicit `LPMultiroomManager.deviceJoinGroup`
method reaches `okhttp3.Call.enqueue`. Four of six join-indicator methods
have a short OkHttp path; none has a selected crypto path within the
searched depth. This verifies a static HTTP-control relationship and is
consistent with the existing local HTTP join experiments. It does not
prove all group flows are HTTP or that the app contains no sender.

A different group-indicator method has direct UDP send and TCP connect
references, and a nearby URL/HTTP path and JNI declaration for state
initialization. It contains no identified native WMRM port constant and
has no selected crypto reference path at the examined depth. This is
not evidence of an implemented WMRM sender. Another UI method reaches
native declarations with names related to HPF response parsing and cloud
registration. Because these are short static neighborhoods, do not infer
runtime execution of these calls during a group operation.

### Crypto indicators have more specific context now

The sole short crypto path from a group/WMRM-indicator root begins in
`DeviceProperty.withJsonConvert`, passes through `convertPsk`, and
reaches a method containing an AES indicator and referencing
`javax.crypto.Cipher.doFinal`. This suggests device-property/PSK
processing rather than the observed TCP 25012 handshake. No AES
transformation or key/data flow established.

All five methods referencing a Blowfish algorithm literal and all five
methods referencing a TEA/XTEA literal are in Bouncy Castle provider
classes. Of 29 methods referencing a DES-category literal, 22 are in
Bouncy Castle, five in Conscrypt, one obfuscated method also references
jCIFS crypto exception and javax Cipher APIs, and one other class
initializer has no selected direct crypto API reference. This narrows
the prior DEX co-occurrence finding; it does not identify the WMRM
encoding.

### Additional native library check (local readelf)

For `libwiimundk.so`, the local dynamic-symbol inventory
(`readelf --dyn-syms --wide`) shows 511 entries, 391 defined entries,
38 Java-style JNI exports, no defined symbol containing WMRM, multiroom,
JoinGroup or SearchGroup case-insensitively, and no direct imported
socket/connect/sendto/recvfrom/send/recv/listen/accept/bind symbol in the
checked list. The three JNI declaration names identified by the bounded
DEX group neighborhoods do appear as exported symbols. This is only
the dynamic symbol table of this one library, not disassembly or
proof of absence of statically linked/indirect/dynamically loaded code.
The raw symbol table and APK remain local.

## Interpretation and next step

The strongest evidence supports the APK as a control client issuing
group commands over HTTP while the separate native TCP session is
handled on the playback device. This is a working architectural
hypothesis, not a proof of where all native code resides. No cipher or
independent master identity is established. Prioritize a supported
vendor WMRM sender SDK/specification or authorized firmware-source
investigation of the device-side grouping component; maintain the
existing offline capture comparisons. Do not equate public GPL
components with availability of a proprietary SDK.

The operator's partial protocol-analyzer output also reproduces five
local pairs contained in one 8-byte block at phase zero, two blocks of
8-byte recurrence, and no 16/32-byte recurrence at tested phases.
The supplied output is truncated, so the complete capture count cannot
be established from that output alone.

Six synthetic DEX/xref tests added. 74 total Python tests and existing
JS smoke test passed. No live hardware action or independent sender
implementation in this change.
