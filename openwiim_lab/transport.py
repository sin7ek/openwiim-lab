"""Offline, bounded analysis of observed Linkplay UDP framing. No audio decoding."""
import ipaddress
import itertools
import struct
from collections import Counter, defaultdict
from statistics import median, mean

MAX_CAPTURE = 16 * 1024 * 1024
MAX_PACKETS = 100_000
MAGIC = b"\x98\xba\xdc\xfe"
PORT = 26002
MAX_STREAMS = 16


def packets(blob):
    formats = {b"\xd4\xc3\xb2\xa1": ("<", 1_000_000),
               b"\xa1\xb2\xc3\xd4": (">", 1_000_000),
               b"\x4d\x3c\xb2\xa1": ("<", 1_000_000_000),
               b"\xa1\xb2\x3c\x4d": (">", 1_000_000_000)}
    if len(blob) > MAX_CAPTURE or len(blob) < 24 or blob[:4] not in formats:
        raise ValueError("Expected classic PCAP (max 16 MiB); convert PCAPNG with editcap -F pcap.")
    order, unit = formats[blob[:4]]
    major, minor, _, _, snap, link = struct.unpack_from(order + "HHIIII", blob, 4)
    if (major, minor) != (2, 4) or link != 1 or not snap:
        raise ValueError("Only classic PCAP 2.4 with Ethernet link type is supported.")
    pos, count = 24, 0
    while pos < len(blob):
        if len(blob) - pos < 16:
            raise ValueError("Truncated PCAP record.")
        sec, fraction, size, original = struct.unpack_from(order + "IIII", blob, pos)
        pos += 16
        count += 1
        if count > MAX_PACKETS or size > snap or size > original or fraction >= unit or pos + size > len(blob):
            raise ValueError("Invalid PCAP record or packet limit exceeded.")
        yield sec * 1_000_000_000 + fraction * (1_000_000_000 // unit), blob[pos:pos+size]
        pos += size


def udp(frame):
    if len(frame) < 14:
        return None
    kind, off = int.from_bytes(frame[12:14], "big"), 14
    while kind in (0x8100, 0x88a8):
        if len(frame) < off + 4:
            return None
        kind, off = int.from_bytes(frame[off+2:off+4], "big"), off+4
    if kind != 0x0800 or len(frame) < off + 20 or frame[off] >> 4 != 4:
        return None
    ihl = (frame[off] & 15) * 4
    total = int.from_bytes(frame[off+2:off+4], "big")
    frag = int.from_bytes(frame[off+6:off+8], "big")
    if ihl < 20 or total < ihl + 8 or off + total > len(frame) or frag & 0x3fff or frame[off+9] != 17:
        return None
    start = off + ihl
    src, dst, size, _ = struct.unpack_from("!HHHH", frame, start)
    if dst != PORT or size < 8 or size > total - ihl:
        return None
    key = (str(ipaddress.IPv4Address(frame[off+12:off+16])), src,
           str(ipaddress.IPv4Address(frame[off+16:off+20])), dst)
    return key, frame[start+8:start+size]


def stats(values):
    return {"min": round(min(values), 6), "median": round(median(values), 6),
            "mean": round(mean(values), 6), "max": round(max(values), 6)} if values else None


def analyze(blob):
    streams = defaultdict(list)
    total = 0
    for ts, frame in packets(blob):
        total += 1
        item = udp(frame)
        if item:
            key, payload = item
            if key not in streams and len(streams) >= MAX_STREAMS:
                raise ValueError("Too many UDP streams; filter capture to relevant players first.")
            streams[key].append((ts, payload))
    reports, local, matches = [], [], []
    for index, (key, records) in enumerate(sorted(streams.items()), 1):
        label = f"stream_{index}"
        local.append({"stream": label, "source": key[0], "source_port": key[1],
                      "destination": key[2], "destination_port": key[3]})
        frames = {}
        sizes, types = Counter(), Counter()
        duplicate, unknown = 0, 0
        for ts, data in records:
            sizes[len(data)] += 1
            if len(data) < 8 or data[:4] != MAGIC or int.from_bytes(data[4:6], "little") != len(data):
                unknown += 1
                continue
            typ = int.from_bytes(data[6:8], "little")
            types[typ] += 1
            if typ != 5 or len(data) != 456:
                continue
            seq, tick = struct.unpack_from("<IQ", data, 12)
            if (seq, tick) in frames:
                duplicate += 1
                continue
            frames[seq, tick] = ts, data
        ordered = sorted(frames.items(), key=lambda item: item[1][0])
        intervals = [(b[1][0]-a[1][0])/1e6 for a,b in zip(ordered, ordered[1:])]
        seqsteps = [(b[0][0]-a[0][0]) % 2**32 for a,b in zip(ordered, ordered[1:])]
        ticks = [b[0][1]-a[0][1] for a,b in zip(ordered, ordered[1:]) if (b[0][0]-a[0][0])%2**32 == 1]
        seconds = sum(intervals)/1000
        rate = (len(ordered)-1)/seconds if seconds > 0 else None
        expected = 10
        reports.append({"stream":label, "packets":len(records), "udp_payload_sizes":dict(sizes),
                        "observed_packet_types":dict(types), "unknown_framing":unknown,
                        "candidate_data_frames":len(frames), "duplicate_frame_keys":duplicate,
                        "sequence_first_last":[ordered[0][0][0],ordered[-1][0][0]] if ordered else None,
                        "nonconsecutive_sequence_transitions":sum(s != 1 for s in seqsteps),
                        "sample_tick_step":stats(ticks), "capture_interval_ms":stats(intervals),
                        "capture_jitter_abs_from_10ms":stats([abs(x-expected) for x in intervals]),
                        "frames_per_second":round(rate,3) if rate else None,
                        "candidate_body_bitrate_bps":round(rate*400*8) if rate else None})
        matches.append((label, key[0], frames))
    comparisons = []
    for (a, source_a, left), (b, source_b, right) in itertools.combinations(matches, 2):
        if source_a != source_b or not left or not right:
            continue
        common = left.keys() & right.keys()
        equal = sum(left[k][1][56:] == right[k][1][56:] for k in common)
        comparisons.append({"streams":[a,b], "matched_sequence_and_tick":len(common),
                            "unmatched_a":len(left)-len(common), "unmatched_b":len(right)-len(common),
                            "identical_full_udp_payloads":sum(left[k][1]==right[k][1] for k in common),
                            "identical_candidate_bodies":equal,
                            "identical_body_fraction":round(equal/len(common),6) if common else None,
                            "capture_a_minus_b_ms":stats([(left[k][0]-right[k][0])/1e6 for k in common])})
    return {"local_streams":local, "report":{"packet_count":total,"streams":reports,
            "comparisons":comparisons, "filter":"IPv4 UDP destination port 26002",
            "header_hypothesis":{"magic_hex":MAGIC.hex(),"length_le_u16_offset":4,
            "type_le_u16_offset":6,"data_type":5,"data_payload_bytes":456,
            "sequence_le_u32_offset":12,"sample_tick_le_u64_offset":16,
            "candidate_body_offset":56,"candidate_body_bytes":400},
            "limitations":["Observed framing hypothesis, not a confirmed codec or protocol specification.",
            "Only complete Ethernet IPv4 UDP packets on port 26002 are inspected.",
            "Capture timing is not receiver playback latency; unmatched frames are not necessarily lost.",
            "Equal candidate bodies do not prove how a receiver decodes them. No raw payload exported."]}}
