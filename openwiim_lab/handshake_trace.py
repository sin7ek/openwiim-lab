"""Offline candidate WMRM control framing. No network or payload export."""
import argparse
import itertools
import json
from collections import Counter

from .control_trace import MAX_INPUTS, capture, read_capture

MARKER_BYTES = 8
MAX_MARKERS = 512
MAX_COMPARISONS = 256
MAX_COMPARE_BYTES = 4096


def direction_report(data, marker, long_prefix):
    # Search all offsets, not just TCP packet or 8-byte boundaries.
    offsets = []
    pos = 0
    while (hit := data.find(marker, pos)) != -1:
        if len(offsets) >= MAX_MARKERS:
            return {"status": "marker_limit_exceeded"}
        offsets.append(hit)
        pos = hit + 1
    if not offsets or offsets[0] != 0 or any(i % 8 for i in offsets):
        return {"status": "marker_alignment_unverified", "marker_count": len(offsets)}
    records = []
    for i, (start, end) in enumerate(zip(offsets, offsets[1:]), 1):
        body = data[start:end]
        records.append((i, start, body))
    # The final island is deliberately not treated as a complete record.
    tail = len(data) - offsets[-1]
    matches = []
    truncated = False
    for (ia, _, a), (ib, _, b) in itertools.combinations(records, 2):
        if len(a) != len(b) or len(a) > MAX_COMPARE_BYTES:
            continue
        if len(matches) >= MAX_COMPARISONS:
            truncated = True
            break
        changes = [j for j in range(0, len(a), 8) if a[j:j+8] != b[j:j+8]]
        matches.append({"records": [ia, ib], "length": len(a),
                        "identical": not changes,
                        "different_aligned_block_offsets": changes})
    return {
        "status": "candidate_framing",
        "prefix_bytes": len(data),
        "marker_offsets": offsets,
        "long_prefix_marker_count": sum(data.startswith(long_prefix, i) for i in offsets),
        "candidate_record_sizes": dict(Counter(len(b) for _, _, b in records)),
        "initial_440_boundary": len(offsets) > 1 and offsets[1] == 440,
        "records": [{"index": i, "offset": start, "length": len(b),
                     "matches_initial_32byte_prefix": b.startswith(long_prefix)}
                    for i, start, b in records],
        "unbounded_tail_bytes": tail,
        "same_length_comparisons": matches,
        "comparisons_truncated": truncated,
    }


def compare_initial(left, right):
    """Compare observed receiver windows and independently bounded master candidates."""
    la, lr, lt = left
    ra, rr, rt = right
    def common(a,b):
        return next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
    def offsets(a,b):
        return [i for i in range(0,min(len(a),len(b))-7,8) if a[i:i+8]==b[i:i+8]]
    rx_equal=offsets(lr,rr)
    result={"sessions":[la,ra],"receiver_window_bytes":len(lr),
            "receiver_common_prefix_bytes":common(lr,rr),
            "receiver_equal_8byte_blocks":len(rx_equal),
            "receiver_different_block_offsets":[i for i in range(0,len(lr),8) if i not in rx_equal]}
    if lt is not None and rt is not None:
        # Distinct repeated blocks outside the first 32 bytes, not pair count.
        a={lt[i:i+8] for i in range(32,len(lt)-7,8)}
        b={rt[i:i+8] for i in range(32,len(rt)-7,8)}
        result["master"]={"candidate_lengths":[len(lt),len(rt)],
                          "same_initial_marker":lt[:8]==rt[:8],
                          "identical":lt==rt,
                          "common_prefix_bytes":common(lt,rt),
                          "equal_aligned_8byte_blocks":len(offsets(lt,rt)),
                          "shared_distinct_body_8byte_blocks":len(a&b)}
    return result


def analyze(blobs, *, independent_markers=False):
    result = []
    first_candidates = []
    markers, prefixes = set(), set()
    eligible = 0
    for i, blob in enumerate(blobs, 1):
        if i > MAX_INPUTS:
            raise ValueError("Supply 1–8 captures.")
        reports, windows = capture(blob, full_prefix=True)
        candidates = {name: (rx, tx, anchored) for name, rx, tx, anchored, _ in windows}
        sessions = []
        for report in reports:
            name = report["session"]
            item = {"session": name}
            rx, tx, anchored = candidates.get(name, (None, None, False))
            if not anchored or rx is None or tx is None:
                item["status"] = "missing_bidirectional_syn_anchored_prefix"
            elif not independent_markers and rx[:32] != tx[:32]:
                item["status"] = "no_shared_initial_32byte_prefix"
            else:
                item["status"] = "candidate_framing"
                eligible += 1
                markers.add(tx[:MARKER_BYTES])
                prefixes.add(tx[:32])
                item["receiver"] = direction_report(rx, rx[:8] if independent_markers else tx[:8],
                                                    rx[:32] if independent_markers else tx[:32])
                item["master"] = direction_report(tx, tx[:8], tx[:32])
                if independent_markers:
                    markers.add(rx[:MARKER_BYTES])
                    prefixes.add(rx[:32])
                    item["shared_initial_8byte_marker"] = rx[:8]==tx[:8]
                    item["shared_initial_32byte_prefix"] = rx[:32]==tx[:32]
                    # RX is an observed fixed window, not necessarily a bounded record.
                    records=item["master"].get("records",[])
                    first=records[0]["length"] if records else 0
                    first_candidates.append((f"capture_{i}/{name}",rx[:440],
                                             tx[:first] if 0<first<=MAX_COMPARE_BYTES else None))
            sessions.append(item)
        result.append({"capture": f"capture_{i}", "sessions": sessions})
    if not result:
        raise ValueError("Supply 1–8 captures.")
    report = {"captures": result, "eligible_sessions": eligible,
            "distinct_initial_8byte_markers": len(markers),
            "distinct_initial_32byte_prefixes": len(prefixes), "limitations": [
        ("Bidirectional SYN-anchored streams with at least 440 contiguous, conflict-free bytes per direction; independently derived directional markers." if independent_markers else "Only bidirectional SYN-anchored streams with at least 440 contiguous, conflict-free bytes per direction and equal initial 32 bytes are analyzed."),
        "The first eight bytes are a candidate marker; internal occurrences could create false boundaries. No decoded length, semantics, encryption or authentication established.",
        "Candidate lengths are distances to the next marker; final tail is never assumed complete, even on FIN. Gaps are never filled.",
        "Only same-direction, same-length marker-bounded records up to 4096 bytes are compared; differences are offsets, not values.",
        "No raw control bytes, device identifiers, paths, fingerprints, network traffic generation or replay."
    ]}
    if independent_markers:
        pairs = []
        truncated = False
        for left,right in itertools.combinations(first_candidates,2):
            if len(pairs)>=MAX_COMPARISONS:
                truncated=True
                break
            pairs.append(compare_initial(left,right))
        report["independent_marker_comparisons"]=pairs
        report["independent_marker_comparisons_truncated"]=truncated
        report["limitations"].append("Independent mode counts markers across both directions; compares 440-byte receiver windows and first bounded master candidates (including different lengths and same-capture sessions). Shared body blocks may be at any aligned offset; no decoded fields or cipher inferred.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcap", nargs="+", help="1–8 private classic Ethernet PCAPs")
    parser.add_argument("--independent-markers",action="store_true",help="Allow different receiver/master initial markers and compare initial candidates")
    args = parser.parse_args()
    if not 1 <= len(args.pcap) <= MAX_INPUTS:
        parser.error("Supply 1–8 captures.")
    try:
        result = analyze((read_capture(p) for p in args.pcap),independent_markers=args.independent_markers)
    except (OSError, ValueError) as e:
        parser.error("Cannot read capture." if isinstance(e, OSError) else str(e))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
