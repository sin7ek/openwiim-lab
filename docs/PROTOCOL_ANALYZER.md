# Offline protocol analyzer — 2026-12-27

This is a research CLI, not an integrated native sender or a cryptographic
implementation. It compares owner-provided captures and optionally inventories
fixed indicators in a local APK/XAPK. No live traffic, replay, key search,
decryption, APK execution, upload, or modification of devices.

## Run

From the repository directory using Python 3.10+ and the standard library:

```bash
python3 -m openwiim_lab.protocol_analyzer \
  evidence/handshake-matrix/*.pcap \
  > evidence/protocol-analysis.json
```

With a local copy of the APK archive (replace the path):

```bash
python3 -m openwiim_lab.protocol_analyzer \
  evidence/handshake-matrix/*.pcap \
  --apk /path/to/WiiM-Home.xapk \
  > evidence/protocol-analysis-apk.json
```

APK-only mode: `python3 -m openwiim_lab.protocol_analyzer --apk /path/to/app.apk`.
Pass 1–16 compatible classic Ethernet captures. If the glob expands to
more than 16, select a subset. The analyzer uses the existing SYN-anchored
TCP control reassembly, excludes gaps/conflicting overlaps and requires
the first receiver and four master candidates to be marker-bounded.
The last unbounded tail is never assumed to be a complete record.
Output includes only statistics, anonymous session labels, offsets, fixed
indicator category counts and validated APK member names. Keep original
captures, APKs and reports in private evidence storage as appropriate.

## Measured result on existing private data

Sixteen captures (nine controlled name variations and seven historical
captures) yielded 14 eligible sessions, with 12 distinct first master
candidates, all 440 bytes. Across the 66 distinct same-length TX1 pairs,
nine have a changed-byte span of at most 16 bytes; **all nine actually
span exactly eight bytes**. The different-bit counts are 29–37 per pair.

The analyzer exhaustively tests each of the phases for widths 4, 8, 16,
and 32 bytes. For the nine local pairs, these phases place all changed
bytes inside one hypothesized block in every pair:

| Width | Compatible phases (relative to candidate start) |
| --- | --- |
| 4 | none |
| 8 | 0 |
| 16 | 0, 8 |
| 32 | 0–8, 16, 24 |

Larger blocks can contain smaller differences, so the phase test alone
does not identify the primitive. The input record boundaries themselves
are already selected using the existing eight-byte marker alignment.

A separate recurrence scan across different RX1/TX1–TX4 ordinal slots,
excluding the first 32 candidate bytes, counts distinct aligned blocks
appearing at different offsets:

| Width | Phase(s) tested | Recurrent distinct blocks |
| --- | --- | --- |
| 4 | 0 | 16 |
| 8 | 0 | 8 |
| 16 | 0, 8 | 0 at either phase |
| 32 | 0, 8, 16, 24 | 0 at all phases |

No blocks skipped by recurrence work limits in these captures.
Examples of eight-byte recurrence: RX1 offset 224 occurs at TX1 168
and TX3 112 in the pooled candidates; a TX1 terminal block at 432
recurs at TX2 232 and TX4 160. These are aggregate cross-slot
comparisons, not proof of equal plaintext or same-session semantics.
The structure is consistent with independently transformed 8-byte
units or repeated serialized tokens. It is not proof of ECB, DES,
Blowfish, encryption, or authentication.

Unique TX1 candidate bodies after omitting the first 32 bytes contain
4,896 bytes, pooled empirical entropy 7.7979 bits/byte. Entropy is
descriptive, affected by finite sample size and shared structure;
it cannot identify a cipher.

## Static APK indicator inventory

On the owner's WiiM Home 3.6.15.261208 XAPK: four DEX files and
17 ELF libraries scanned (21 members). Fixed exact DEX string counts:

| DEX | WMRM | Group | DES | Blowfish | TEA/XTEA | AES | jCIFS descriptor strings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| classes.dex | 0 | 0 | 0 | 0 | 0 | 4 | 0 |
| classes2.dex | 0 | 0 | 1 | 0 | 0 | 5 | 1 |
| classes3.dex | 3 | 1 | 2 | 0 | 0 | 6 | 107 |
| classes4.dex | 0 | 1 | 7 | 2 | 2 | 9 | 0 |

Counts represent string-table entries and namespace-prefixed descriptor
strings, not executed calls or class totals. classes4.dex also contains
426 Conscrypt namespace descriptor strings. Native ELF ASCII inventory:
libconscrypt_jni.so has DES/AES and symbol-like DES_/EVP_ tokens;
libmmkv.so has AES tokens; libmodpdfium.so has AES and TEA-category
tokens. No fixed WMRM, group, DES, Blowfish, TEA or AES indicator
matched in libwiimundk.so with this inventory. Absence of tokens is
not proof that code is absent; the inventory does not decompile,
resolve symbols, or link a crypto call to a protocol operation.

The DES/WMRM DEX co-occurrence is a lead only: jCIFS and other crypto
libraries are clear confounders. No evidence yet identifies a WMRM
cipher. The next useful static step is a scoped, authorized
call-site review from group-control methods to crypto APIs, rather
than interpreting string proximity as proof. A supported vendor sender
SDK remains a separate priority.

Seven synthetic tests added (68 total Python tests and existing JS
smoke test passed). No network activity needed to run the analyzers.

### Follow-up: instruction-boundary cross-references

The proposed targeted APK call-site review has been run. See
[APK cross-reference research](APK_XREF_RESEARCH.md) for the actual
static method and transport results, which narrow the earlier crypto
string co-occurrence hypothesis.

### Legacy master directional markers

The Arylic capture does not meet the matrix's shared-initial-prefix
assumption. Use the separate opt-in independent-marker handshake trace
mode as described in [legacy master research](LEGACY_MASTER_RESEARCH.md).
Do not treat its exclusion from the original matrix as invalid traffic.
