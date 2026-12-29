"""Verify every expected PCM byte and compare common sample positions on wire."""
import hashlib
from itertools import combinations
from . import master_wire

def inspect(blob,route,master,expected_frames):
    flows,count,duration=master_wire.session_flows(blob)
    candidates=[f for f in flows if f["port"]==26001 and
                f["key"][0]==route["ip"] and f["key"][2]==master]
    if len(candidates)!=1:
        raise ValueError(f"Expected exactly one media connection, found {len(candidates)}")
    f=candidates[0]
    raw,ends,times,tcp=master_wire.reassemble(f["server"])
    records=master_wire.parse_records(raw,ends,times)
    digest=hashlib.sha256(); timing={}; metadata={}
    offset=0; frames=0; media_count=0; meta_count=0
    for rate,seq,sample,pos,tick,cap,codec,n in records:
        size=56+(n*4 if codec=="pcm" else 0)
        if codec=="pcm":
            if rate!=route["wire_rate"] or seq!=media_count or sample!=frames or n!=1024:
                raise ValueError("Unexpected codec marker, sequence, sample position or record size")
            digest.update(raw[offset+56:offset+size])
            timing[sample]=cap
            frames+=n;media_count+=1
        elif codec is None:
            meta_count+=1
        else:
            raise ValueError("Unexpected non-PCM media")
        if tick: metadata[pos]=tick
        offset+=size
    if offset!=len(raw): raise ValueError("Not a complete PCM stream")
    actual=digest.hexdigest()
    intervals=[(b-a)/1e6 for a,b in zip(timing.values(),list(timing.values())[1:])]
    result=dict(pair=route["pair"],channels=route["channels"],role=route["role"],
        ip=route["ip"],frames=frames,expected_frames=expected_frames,wire_header_rate=route["wire_rate"],
        payload_sha256=actual,expected_sha256=route["expected_sha256"],media_records=media_count,
        metadata_records=meta_count,verified=frames==expected_frames and actual==route["expected_sha256"],
        tcp=tcp,capture_packets=count,record_interval_ms=master_wire.stat(intervals),
        zero_receive_window_packets=sum(w==0 for t,s,fl,w,b in f["client"]),
        timing_metadata=master_wire.time_metadata(records,48000))
    return result,timing,metadata

def compare(timings,metadata):
    rows=[]
    for a,b in combinations(timings,2):
        common=sorted(timings[a].keys()&timings[b].keys())
        diff=[(timings[b][x]-timings[a][x])/1e6 for x in common]
        positions=metadata[a].keys()&metadata[b].keys()
        stamp=[(metadata[b][x]-metadata[a][x])/1e6 for x in positions]
        rows.append(dict(first=a,second=b,common_media_records=len(common),
            capture_delta_ms=master_wire.stat(diff),capture_end_minus_start_ms=round(diff[-1]-diff[0],6) if diff else None,
            common_metadata_positions=len(positions),candidate_timestamp_delta_ms=master_wire.stat(stamp),
            note="Capture delta is TCP record availability at NUC, not receiver/DAC offset. Candidate metadata is not a vendor specification."))
    return rows
