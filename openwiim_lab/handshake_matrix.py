"""Offline cross-session comparison of initial marker-bounded control candidates."""
import argparse
import itertools
import json

from .control_trace import capture, read_capture
from .handshake_trace import direction_report, MAX_COMPARE_BYTES

MAX_INPUTS = 16
MAX_SESSIONS = 32
MAX_PAIRS = 256
SLOTS = (("receiver", 1), ("master", 1), ("master", 2),
         ("master", 3), ("master", 4))


def extract(data, marker, prefix, count):
    report = direction_report(data, marker, prefix)
    if report["status"] != "candidate_framing":
        return []
    return [data[r["offset"]:r["offset"]+r["length"]]
            if r["length"] <= MAX_COMPARE_BYTES else None
            for r in report["records"][:count]]


def compare(a, b):
    if a is None or b is None:
        return {"status": "unavailable"}
    if len(a) != len(b):
        return {"status": "different_lengths", "lengths": [len(a), len(b)]}
    offsets = [i for i in range(0, len(a), 8) if a[i:i+8] != b[i:i+8]]
    distances = [sum((x ^ y).bit_count() for x, y in zip(a[i:i+8], b[i:i+8]))
                 for i in offsets]
    return {"status": "equal_length", "length": len(a),
            "identical": not offsets, "different_block_offsets": offsets,
            "changed_block_bit_distances": distances,
            "total_different_bits": sum(distances)}


def collect_sessions(blobs):
    """Internal private record collection shared by the offline analyzers."""
    sessions = []
    skipped = []
    count = 0
    for count, blob in enumerate(blobs, 1):
        if count > MAX_INPUTS:
            raise ValueError("Supply 1–16 captures.")
        reports, windows = capture(blob, full_prefix=True)
        candidates = {name: (rx, tx, anchored)
                      for name, rx, tx, anchored, _ in windows}
        for report in reports:
            label = f"capture_{count}/{report['session']}"
            rx, tx, anchored = candidates.get(report["session"], (None, None, False))
            if not anchored or rx is None or tx is None or rx[:32] != tx[:32]:
                skipped.append(label)
                continue
            r = extract(rx, tx[:8], tx[:32], 1)
            t = extract(tx, tx[:8], tx[:32], 4)
            if not r or len(t) != 4 or any(x is None for x in r+t):
                skipped.append(label)
                continue
            if len(sessions) >= MAX_SESSIONS:
                raise ValueError("Too many eligible sessions; filter captures.")
            sessions.append((label, r+t))
    if not count:
        raise ValueError("Supply 1–16 captures.")
    return sessions, skipped


def analyze(blobs):
    sessions, skipped = collect_sessions(blobs)
    classes = []
    for i, (direction, index) in enumerate(SLOTS):
        groups = {}
        for label, records in sessions:
            groups.setdefault(records[i], []).append(label)
        classes.append({"direction": direction, "record_index": index,
                        "classes": [{"length": len(body), "sessions": labels}
                                    for body, labels in groups.items()]})
    pairs = []
    truncated = False
    for (a, ar), (b, br) in itertools.combinations(sessions, 2):
        if len(pairs) == MAX_PAIRS:
            truncated = True
            break
        pairs.append({"sessions": [a,b],
                      "records": [{"direction": direction, "record_index": index,
                                   **compare(x,y)}
                                  for (direction,index),x,y in zip(SLOTS,ar,br)]})
    return {"eligible_sessions": len(sessions), "skipped_sessions": skipped,
            "equivalence_classes": classes, "pairs": pairs, "pairs_truncated": truncated,
            "limitations": [
                "Requires first receiver and four master candidates bounded by the repeated eight-byte marker, bidirectional SYN anchoring, and shared initial 32-byte prefix.",
                "Ordinal alignment is a comparison hypothesis, not a decoded message type or proof of common role.",
                "Only same-length marker-bounded candidates up to 4096 bytes are compared at aligned eight-byte offsets.",
                "Bit distances correspond to the listed changed offsets; they measure diffusion, not a cipher, key, field or authentication.",
                "No raw bytes, addresses, fingerprints, filenames, decryption or traffic generation."
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcap", nargs="+", help="1–16 private classic Ethernet PCAPs")
    args = parser.parse_args()
    if not 1 <= len(args.pcap) <= MAX_INPUTS:
        parser.error("Supply 1–16 captures.")
    try:
        result = analyze(read_capture(p) for p in args.pcap)
    except (OSError, ValueError) as e:
        parser.error("Cannot read capture." if isinstance(e, OSError) else str(e))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
