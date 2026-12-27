"""Offline WMRM structural hypothesis tests and bounded APK indicator inventory.

No packet generation, payload export, decryption, key search or APK execution.
"""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
from itertools import combinations
import json
import math
from pathlib import Path
import re
import struct
import zipfile

from .handshake_matrix import collect_sessions, SLOTS, MAX_INPUTS
from .control_trace import read_capture

WIDTHS = (4, 8, 16, 32)
MIB = 1024 * 1024
MAX_CONTAINER = 192 * MIB
MAX_MEMBER = 32 * MIB
MAX_EXPANDED = 384 * MIB
MAX_ENTRIES = 24000
MAX_STRINGS = 500000
MAX_BLOCK_POSITIONS = 64
MAX_POSITION_PAIRS = 100000

# Entire strings only for DEX, ASCII token boundaries for native inventory.
INDICATORS = {
    "wmrm": r"(?i:wmrm(?:_version|_sub_ver|_capability)?)",
    "group": r"(?i:SearchGroup|JoinGroupMaster|JoinGroup|ConnectMasterAp)",
    "des": r"(?i:DES(?:ede)?(?:/[A-Z0-9]+(?:/[A-Z0-9]+)?)?)",
    "blowfish": r"(?i:Blowfish(?:/[A-Z0-9]+(?:/[A-Z0-9]+)?)?)",
    "tea": r"(?i:TEA|XTEA)",
    "aes": r"(?i:AES(?:/[A-Z0-9]+(?:/[A-Z0-9]+)?)?)",
}
INDICATOR_RE = {k: re.compile(v.encode()) for k, v in INDICATORS.items()}
NATIVE_RE = {k: re.compile(rb"(?<![A-Za-z0-9_])(?:" + v.encode()
                           + rb")(?![A-Za-z0-9_])") for k, v in INDICATORS.items()}
NATIVE_SYMBOLS = {
    "des_symbols": re.compile(rb"(?<![A-Za-z0-9_])DES_[A-Za-z0-9_]+"),
    "blowfish_symbols": re.compile(rb"(?<![A-Za-z0-9_])BF_[A-Za-z0-9_]+"),
    "evp_symbols": re.compile(rb"(?<![A-Za-z0-9_])EVP_[A-Za-z0-9_]+"),
}
NAMESPACES = {
    "jcifs": b"Ljcifs/",
    "conscrypt": b"Lorg/conscrypt/",
    "linkplay": b"Lcom/linkplay/",
    "lpms": b"Lcom/lpms/",
    "crypto_api": b"Ljavax/crypto/",
}


def entropy(data):
    if not data:
        return None
    return round(-sum((n / len(data)) * math.log2(n / len(data))
                      for n in Counter(data).values()), 4)


def distribution(records):
    # Deduplicate exact candidates so baseline repetition does not weight entropy.
    unique = set(records)
    return {"observed_records": len(records), "distinct_records": len(unique),
            "length_histogram": dict(sorted(Counter(map(len, records)).items())),
            "pooled_unique_body_entropy_bits_per_byte": entropy(
                b"".join(sorted(x[32:] for x in unique))),
            "unique_body_bytes": sum(max(0, len(x)-32) for x in unique)}


def phase_sweep(records):
    """Compare every distinct same-length pair; keep local differences separately."""
    pairs = []
    for a, b in combinations(sorted(set(records)), 2):
        if len(a) != len(b):
            continue
        changed = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if changed:
            pairs.append((changed, sum((a[i] ^ b[i]).bit_count() for i in changed)))
    local = [(p, bits) for p, bits in pairs if p[-1] - p[0] < 16]
    profiles = []
    for width in WIDTHS:
        phases = []
        for phase in range(width):
            counts = Counter(len({(i-phase)//width for i in p}) for p, _ in local)
            phases.append({"phase": phase, "affected_block_histogram": dict(sorted(counts.items()))})
        profiles.append({"width": width, "phases": phases})
    return {"distinct_same_length_pairs": len(pairs),
            "local_pairs_span_at_most_16_bytes": len(local),
            "local_pair_changed_bit_histogram": dict(sorted(Counter(n for _, n in local).items())),
            "local_pair_span_histogram": dict(sorted(Counter(p[-1]-p[0]+1 for p, _ in local).items())),
            "width_phase_profiles": profiles}


def recurrence(records_by_slot, width, body_start=32):
    """Cross-slot exact block recurrence at different offsets, not raw block values."""
    positions = defaultdict(set)
    for slot, records in enumerate(records_by_slot):
        for body in sorted(set(records)):
            for i in range(body_start, len(body)-width+1, width):
                positions[body[i:i+width]].add((slot, i))
    # Count distinct byte blocks, not record/session frequency. A common block
    # appearing in many records at the same slot/offset contributes only once.
    pairs = Counter()
    recurrent = skipped = processed = 0
    for where in positions.values():
        size = len(where)
        work = size * (size-1)//2
        if size > MAX_BLOCK_POSITIONS or processed + work > MAX_POSITION_PAIRS:
            skipped += 1
            continue
        processed += work
        hits = [(a, b) for a,b in combinations(sorted(where), 2)
                if a[0] != b[0] and a[1] != b[1]]
        if hits:
            recurrent += 1
            pairs.update(hits)
    return {"width": width, "start_offset": body_start,
            "unique_aligned_blocks": len(positions),
            "distinct_blocks_recurrent_across_slots_at_different_offsets": recurrent,
            "distinct_position_pairs": len(pairs),
            "blocks_skipped_by_position_or_work_limit": skipped,
            "top_position_pairs": [
                {"slots": [list(SLOTS[a[0]]), list(SLOTS[b[0]])],
                 "offsets": [a[1],b[1]], "distinct_matching_blocks": n}
                for (a,b),n in sorted(pairs.items(), key=lambda x:(-x[1],x[0]))[:24]]}


def analyze(blobs):
    sessions, skipped = collect_sessions(blobs)
    by_slot = [[records[i] for _,records in sessions] for i in range(len(SLOTS))]
    return {"eligible_sessions": len(sessions), "skipped_sessions": skipped,
            "slots": [{"direction": d, "index": i, **distribution(recs)}
                      for (d,i),recs in zip(SLOTS,by_slot)],
            "master_first_candidate_alignment": phase_sweep(by_slot[1]),
            "cross_slot_recurrence": [recurrence(by_slot,w,32+phase)
                                      for w in WIDTHS for phase in range(0,w,8)],
            "limitations": [
                "Marker-bounded candidates and ordinal slots are hypotheses. The marker parser already requires eight-byte aligned boundaries.",
                "Phase sweep counts bins intersecting changed bytes, including incomplete edge bins. The local subset is selected by a changed span of at most 16 bytes, not by cipher width.",
                "Multiple widths/phases can explain the same difference; recurrence and entropy do not identify a cipher, padding, mode, key or identity field.",
                "Entropy pools unique candidate bodies after omitting the first 32 bytes; finite samples and repeated structure affect estimates.",
                "Recurrence checks eight-byte-spaced phases beyond the first 32 bytes and skips high-frequency blocks or remaining blocks above the position-pair work limit; skipped counts are explicit.",
                "Only aggregate counts, offsets and anonymous session labels; no raw payloads or fingerprints."]}


def dex_strings(data):
    if len(data) < 112 or not re.fullmatch(rb"dex\n[0-9]{3}\x00", data[:8]):
        raise ValueError("Invalid DEX header.")
    file_size, header_size, endian = struct.unpack_from("<III", data, 32)
    count, off = struct.unpack_from("<II", data, 56)
    if file_size != len(data) or header_size != 112 or endian != 0x12345678:
        raise ValueError("Unsupported DEX layout.")
    if count > MAX_STRINGS or off + 4*count > len(data) or (count and off < 112):
        raise ValueError("Invalid DEX string table.")
    for (pos,) in struct.iter_unpack("<I",data[off:off+4*count]):
        if not 112 <= pos < len(data):
            raise ValueError("Invalid DEX string offset.")
        for _ in range(5): # skip bounded ULEB128 UTF-16 length
            if pos >= len(data):
                raise ValueError("Truncated DEX length.")
            value = data[pos]
            pos += 1
            if value < 128:
                break
        else:
            raise ValueError("Invalid DEX string length.")
        end = data.find(b"\x00",pos,min(len(data),pos+1024))
        if end != -1:
            yield data[pos:end] # ASCII indicators only; no arbitrary string decoding


def dex_inventory(data):
    hits, namespaces = Counter(), Counter()
    for s in dex_strings(data):
        for key, pattern in INDICATOR_RE.items():
            if pattern.fullmatch(s):
                hits[key] += 1
        for key,prefix in NAMESPACES.items():
            if s.startswith(prefix):
                namespaces[key] += 1
    return {"exact_indicator_strings": dict(hits), "namespace_descriptor_strings": dict(namespaces)}


def native_inventory(data):
    if not data.startswith(b"\x7fELF"):
        raise ValueError("Expected ELF native library.")
    return {"indicator_occurrences": {k:n for k,p in NATIVE_RE.items()
                                      if (n:=sum(1 for _ in p.finditer(data)))},
            "symbol_like_occurrences": {k:n for k,p in NATIVE_SYMBOLS.items()
                                        if (n:=sum(1 for _ in p.finditer(data)))}}


def apk_inventory(path, *, dex_reader=dex_inventory, native_reader=native_inventory):
    if Path(path).stat().st_size > MAX_CONTAINER:
        raise ValueError("APK/XAPK exceeds input limit.")
    expanded = selected = 0
    result = []
    def read(z, member, limit):
        nonlocal expanded, selected
        selected += 1
        if selected > 512:
            raise ValueError("Too many selected APK members.")
        if member.file_size > limit or expanded + member.file_size > MAX_EXPANDED:
            raise ValueError("APK expanded member limit exceeded.")
        expanded += member.file_size
        with z.open(member) as f:
            data = f.read(member.file_size+1)
        if len(data) != member.file_size:
            raise ValueError("APK member size mismatch.")
        return data

    def scan(z, label, nested_allowed):
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES:
            raise ValueError("APK entry count exceeds limit.")
        for idx, m in enumerate(entries,1):
            name = m.filename
            if nested_allowed and name.lower().endswith(".apk"):
                with zipfile.ZipFile(BytesIO(read(z,m,MAX_CONTAINER))) as inner:
                    scan(inner,f"{label}/apk_{idx}",False)
            elif re.fullmatch(r"classes(?:[0-9]+)?\.dex",name):
                result.append({"archive":label,"member":name,"kind":"dex",
                               **dex_reader(read(z,m,MAX_MEMBER))})
            elif native_reader is not None and re.fullmatch(r"lib/[A-Za-z0-9_-]+/[A-Za-z0-9_.+-]+\.so",name):
                result.append({"archive":label,"member":name,"kind":"elf",
                               **native_reader(read(z,m,MAX_MEMBER))})
    with zipfile.ZipFile(path) as z:
        scan(z,"input",True)
    return {"members":result,"limitations":[
        "Static inventory of DEX string-table entries and ELF ASCII token occurrences, not method call sites, exported symbol tables, or executed code.",
        "Co-occurrence within a DEX or ELF does not establish a relationship to WMRM. Obfuscated/encrypted/compressed strings and non-ASCII variants can be missed.",
        "Only fixed indicator categories, counts and validated member names emitted; no APK extraction, arbitrary strings, keys or code execution."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcap",nargs="*",help="Up to 16 private classic Ethernet captures")
    parser.add_argument("--apk",help="Optional local APK or XAPK (static indicator inventory)")
    args=parser.parse_args()
    if not args.pcap and not args.apk or len(args.pcap)>MAX_INPUTS:
        parser.error("Supply 1–16 captures and/or a local APK/XAPK.")
    try:
        result={}
        if args.pcap:
            result["capture_analysis"]=analyze(read_capture(p) for p in args.pcap)
        if args.apk:
            result["apk_inventory"]=apk_inventory(args.apk)
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError):
        parser.error("Cannot analyze input; check format and resource limits.")
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
