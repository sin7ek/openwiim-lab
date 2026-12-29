"""Verify every expected PCM byte and compare common sample positions on wire."""
import hashlib
import math
import struct
from itertools import combinations
from . import master_wire, pcm_matrix

TONE_HZ=(440,660,550,80,770,990,880,1100)
RATE=48000

def check_diagnostic(prefix,pair,settings):
    """Independent sample predictions from the documented tones and matrix.
    Compare sparse samples over a complete eight-second sequence, not just
    the sender's digest. All bytes across the entire run are hashed separately.
    """
    if len(prefix)<8*RATE*4:raise ValueError("Incomplete diagnostic cycle")
    matrix=pcm_matrix.validate(settings.get("matrix",pcm_matrix.preset()))[pair]
    gains=[10**(g/20) for g in settings.get("gain_db",[0]*8)]
    delays=[round(d*RATE/1000) for d in settings.get("delay_ms",[0]*8)]
    peak=round(32767*10**(-26/20))
    sequence=settings.get("pattern","sequence")=="sequence"
    mismatches=[0,0]; maximum=[0,0]; count=0
    for frame in range(0,8*RATE,31):
        values=[]
        for i,hz in enumerate(TONE_HZ):
            n=frame-delays[i]
            sec,k=divmod(n,RATE)
            if n<0 or (sequence and sec%8!=i):v=0
            else:
                fade=min(1,k/1440,(RATE-k-1)/1440) if sequence else 1
                v=round(peak*fade*math.sin(2*math.pi*hz*k/RATE))
            values.append(max(-32768,min(32767,round(v*gains[i]))))
        actual=struct.unpack_from("<hh",prefix,frame*4)
        for c,row in enumerate(matrix):
            expected=max(-32768,min(32767,round(sum(v*w for v,w in zip(values,row)))))
            error=abs(expected-actual[c])
            mismatches[c]+=error>1
            maximum[c]=max(maximum[c],error)
        count+=1
    return {"verified":not any(mismatches),"samples_per_output":count,"mismatches":mismatches,
            "max_abs_error_lsb":maximum,"matrix":matrix,
            "note":"Independent sparse sample predictions over first eight seconds, 1 LSB tolerance; full-duration bytes verified separately."}

def inspect(blob,route,master,expected_frames,report=None):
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
    settings=report.get("settings",{}) if report else {}
    diagnostic=report is not None and settings.get("source","test")=="test"
    prefix=bytearray()
    for rate,seq,sample,pos,tick,cap,codec,n in records:
        size=56+(n*4 if codec=="pcm" else 0)
        if codec=="pcm":
            if rate!=route["wire_rate"] or seq!=media_count or sample!=frames or n!=1024:
                raise ValueError("Unexpected codec marker, sequence, sample position or record size")
            payload=raw[offset+56:offset+size]
            digest.update(payload)
            if diagnostic and len(prefix)<8*RATE*4:
                prefix.extend(payload[:8*RATE*4-len(prefix)])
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
        metadata_records=meta_count,verified=frames==expected_frames and actual==route["expected_sha256"] and not tcp.get("gap_bytes",0),
        tcp=tcp,capture_packets=count,record_interval_ms=master_wire.stat(intervals),
        zero_receive_window_packets=sum(w==0 for t,s,fl,w,b in f["client"]),
        timing_metadata=master_wire.time_metadata(records,48000))
    if "matrix" in route:result["matrix"]=route["matrix"]
    if diagnostic:
        result["diagnostic_routing"]=check_diagnostic(prefix,route["pair"],settings)
        result["verified"] &= result["diagnostic_routing"]["verified"]
        if "matrix" in route:
            result["verified"] &= route["matrix"]==result["diagnostic_routing"]["matrix"]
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
