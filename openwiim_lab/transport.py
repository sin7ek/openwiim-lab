"""Offline, bounded analysis of observed Linkplay UDP framing. No audio decoding."""
import ipaddress
import itertools
import json
import re
import struct
from collections import Counter, defaultdict
from statistics import median, mean

MAX_CAPTURE = 16 * 1024 * 1024
MAX_PACKETS = 100_000
MAGIC = b"\x98\xba\xdc\xfe"
PORT = 26002
MAX_STREAMS = 16


def packets(blob, *, max_capture=MAX_CAPTURE):
    formats = {b"\xd4\xc3\xb2\xa1": ("<", 1_000_000),
               b"\xa1\xb2\xc3\xd4": (">", 1_000_000),
               b"\x4d\x3c\xb2\xa1": ("<", 1_000_000_000),
               b"\xa1\xb2\x3c\x4d": (">", 1_000_000_000)}
    if len(blob) > max_capture or len(blob) < 24 or blob[:4] not in formats:
        raise ValueError(f"Expected classic PCAP (max {max_capture // (1024*1024)} MiB); convert PCAPNG with editcap -F pcap.")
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


def ip_transport(frame):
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
    if ihl < 20 or total < ihl + 8 or off + total > len(frame) or frag & 0x3fff:
        return None
    start = off + ihl
    proto = frame[off+9]
    src, dst = struct.unpack_from("!HH", frame, start)
    if proto == 17:
        size = int.from_bytes(frame[start+4:start+6], "big")
        if size < 8 or size > total - ihl:
            return None
        payload, flags = frame[start+8:start+size], 0
    elif proto == 6 and total-ihl >= 20:
        header = (frame[start+12] >> 4)*4
        if not 20 <= header <= total-ihl:
            return None
        payload, flags = frame[start+header:off+total], frame[start+13]
    else:
        return None
    key = (str(ipaddress.IPv4Address(frame[off+12:off+16])), src,
           str(ipaddress.IPv4Address(frame[off+16:off+20])), dst)
    return proto, key, payload, flags


def udp(frame):
    item = ip_transport(frame)
    if item and item[0] == 17 and item[1][3] == PORT:
        return item[1], item[2]
    return None


def stats(values):
    return {"min": round(min(values), 6), "median": round(median(values), 6),
            "mean": round(mean(values), 6), "max": round(max(values), 6)} if values else None


CONTROL_PORTS = {18008, 24012, 25012, 26001}
MAX_CONTROL_FLOWS = 64
ALIGN_NS = 250_000_000


class SessionSummary:
    """Summarize observed messages without exporting addresses or private bodies."""
    def __init__(self):
        self.start = None
        self.end = None
        self.endpoints = {}
        self.flows = {}
        self.clock = {}
        self.announcements = []
        self.ignored_flows = 0

    def relative(self, ts):
        return round((ts-self.start)/1e9, 6)

    def label(self, ip):
        return self.endpoints.setdefault(ip, f"endpoint_{len(self.endpoints)+1}")

    def observe(self, ts, item):
        if not item:
            return
        proto, key, data, flags = item
        src, sport, dst, dport = key
        if ((proto == 17 and dport == 18004) or (proto == 6 and dport == 18008)) and data.startswith(b"{") and len(data) < 8192:
            try:
                msg = json.loads(data)
            except (ValueError, UnicodeError, RecursionError):
                msg = {}
            if isinstance(msg, dict) and msg.get("WMRM") == "SearchGroup":
                roles = msg.get("channels")
                version = msg.get("version")
                if (isinstance(roles, list) and len(roles) <= 64
                    and all(type(r) is int and -1 <= r <= 255 for r in roles)
                    and isinstance(version,str) and re.fullmatch(r"[0-9.]{1,16}",version)
                    and len(self.announcements) < 128):
                    self.announcements.append({"capture_s":self.relative(ts),"transport":"UDP" if proto==17 else "TCP",
                      "port":dport,"source":self.label(src),"destination":self.label(dst),
                      "wmrm":"SearchGroup","version":version,"channel_roles":roles})
        if proto != 6:
            return
        if sport in CONTROL_PORTS and dport not in CONTROL_PORTS:
            port, flow, direction = sport,(dst,dport,src,sport),"server"
        elif dport in CONTROL_PORTS and sport not in CONTROL_PORTS:
            port, flow, direction = dport,key,"client"
        else:
            return
        if flow not in self.flows:
            if len(self.flows) >= MAX_CONTROL_FLOWS:
                self.ignored_flows += 1
                return
            self.flows[flow]={"flow":f"tcp_{len(self.flows)+1}","service_port":port,
              "client":self.label(flow[0]),"server":self.label(flow[2]),"first_s":self.relative(ts),
              "packets":0,"client_data_segments":0,"server_data_segments":0,
              "client_payload_bytes":0,"server_payload_bytes":0,"syn":0,"fin":0,"rst":0}
        f=self.flows[flow]
        f["last_s"]=self.relative(ts)
        f["packets"]+=1
        f["syn"]+=bool(flags&2)
        f["fin"]+=bool(flags&1)
        f["rst"]+=bool(flags&4)
        if data:
            f[direction+"_data_segments"]+=1
            f[direction+"_payload_bytes"]+=len(data)
        # Exact single-segment 32-byte hypothesis; no TCP reassembly.
        if port==24012 and len(data)==32:
            seq,kind,client,server,reserved=struct.unpack("<IIQQQ",data)
            if reserved or (direction=="client" and (kind!=0 or server!=0)) or (direction=="server" and kind!=1):
                return
            if direction=="client" or kind==1:
                clock=self.clock.setdefault(flow,{"client":{},"server":{}})
                clock[direction].setdefault((seq,client),(ts,server))

    def result(self):
        clocks=[]
        for flow,c in self.clock.items():
            req,rsp=c["client"],c["server"]
            common=sorted((k for k in req.keys()&rsp.keys() if rsp[k][0]>=req[k][0]),key=lambda k:req[k][0])
            clocks.append({"flow":self.flows[flow]["flow"],"candidate_requests":len(req),
              "candidate_responses":len(rsp),"matched_sequence_echo":len(common),
              "capture_response_minus_request_ms":stats([(rsp[k][0]-req[k][0])/1e6 for k in common]),
              "request_interval_ms":stats([(req[b][0]-req[a][0])/1e6 for a,b in zip(common,common[1:])]),
              "candidate_client_tick_step":stats([b[1]-a[1] for a,b in zip(common,common[1:])]),
              "candidate_server_tick_step":stats([rsp[b][1]-rsp[a][1] for a,b in zip(common,common[1:])])})
        return {"capture_duration_s":self.relative(self.end) if self.start is not None else 0,
          "wmrm_announcements":self.announcements,"tcp_flows":list(self.flows.values()),"candidate_clock_exchanges":clocks,
          "ignored_control_packets":self.ignored_flows,
          "limitations":"Observed service ports and single-segment hypotheses; no TCP reassembly, decryption or playback. Clock exchanges are not acoustic or end-to-end delay."}


def analyze(blob):
    streams = defaultdict(list)
    total = 0
    sessions = SessionSummary()
    for ts, frame in packets(blob):
        total += 1
        if sessions.start is None: sessions.start=ts
        sessions.end=ts
        item = ip_transport(frame)
        sessions.observe(ts,item)
        if item and item[0]==17 and item[1][3]==PORT:
            _, key, payload, _ = item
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
        reports.append({"stream":label, "packets":len(records), "first_capture_s":sessions.relative(records[0][0]),
                        "last_capture_s":sessions.relative(records[-1][0]), "udp_payload_sizes":dict(sizes),
                        "observed_packet_types":dict(types), "unknown_framing":unknown,
                        "candidate_data_frames":len(frames), "duplicate_frame_keys":duplicate,
                        "sequence_first_last":[ordered[0][0][0],ordered[-1][0][0]] if ordered else None,
                        "nonconsecutive_sequence_transitions":sum(s != 1 for s in seqsteps),
                        "sample_tick_step":stats(ticks), "capture_interval_ms":stats(intervals),
                        "capture_jitter_abs_from_10ms":stats([abs(x-expected) for x in intervals]),
                        "frames_per_second":round(rate,3) if rate else None,
                        "candidate_body_bitrate_bps":round(rate*400*8) if rate else None})
        matches.append((label, key[0], key[2], frames))
    comparisons = []
    for (a, source_a, dest_a, left), (b, source_b, dest_b, right) in itertools.combinations(matches, 2):
        if source_a != source_b or dest_a == dest_b or not left or not right:
            continue
        lt=[v[0] for v in left.values()]; rt=[v[0] for v in right.values()]
        if max(min(lt),min(rt))>min(max(lt),max(rt))+ALIGN_NS:
            continue
        shared = left.keys() & right.keys()
        common = {k for k in shared if abs(left[k][0]-right[k][0]) <= ALIGN_NS}
        if not common:
            continue
        equal = sum(left[k][1][56:] == right[k][1][56:] for k in common)
        comparisons.append({"streams":[a,b], "matched_sequence_and_tick":len(common),
                            "same_key_outside_alignment":len(shared)-len(common), "unmatched_a":len(left)-len(common), "unmatched_b":len(right)-len(common),
                            "identical_full_udp_payloads":sum(left[k][1]==right[k][1] for k in common),
                            "identical_candidate_bodies":equal,
                            "identical_body_fraction":round(equal/len(common),6) if common else None,
                            "capture_a_minus_b_ms":stats([(left[k][0]-right[k][0])/1e6 for k in common])})
    return {"local_streams":local, "report":{"packet_count":total,"streams":reports,
            "comparisons":comparisons, "session":sessions.result(), "filter":"IPv4 UDP audio port 26002 and selected WMRM control ports",
            "header_hypothesis":{"magic_hex":MAGIC.hex(),"length_le_u16_offset":4,
            "type_le_u16_offset":6,"data_type":5,"data_payload_bytes":456,
            "sequence_le_u32_offset":12,"sample_tick_le_u64_offset":16,
            "candidate_body_offset":56,"candidate_body_bytes":400},
            "limitations":["Observed framing hypothesis, not a confirmed codec or protocol specification.",
            "Only complete Ethernet IPv4 UDP audio and selected control-port packets are inspected.",
            "Comparisons require distinct receivers, same source and sequence/tick matches within a 250 ms capture window; restarts may reuse keys.",
            "Capture timing is not receiver playback latency; unmatched frames are not necessarily lost.",
            "Equal candidate bodies do not prove how a receiver decodes them. No raw payload exported."]}}
