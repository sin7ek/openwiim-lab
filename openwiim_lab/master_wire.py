#!/usr/bin/env python3
"""Offline, aggregate-only TCP WMRM timing inspection for private test PCAPs.

Candidate frame, sample-position and time field semantics are observations
from A31 stereo PCM and MP3 traces, not a vendor specification. No audio decoding,
payload export, network access or device control.
"""
import argparse
import bisect
from collections import Counter
import json
from pathlib import Path
from statistics import median
import struct
from .transport import packets, ip_transport

MAX_CAPTURE = 64*1024*1024
MAX_SESSIONS = 64
PORTS = (24012,26001)
MAGIC = b"\x98\xba\xdc\xfe"
MASK = 0xffffffff


def stat(v):
    if not v:
        return None
    a = sorted(v)
    return dict(min=round(a[0],6),median=round(median(a),6),
                p95=round(a[round((len(a)-1)*.95)],6),max=round(a[-1],6))


def session_flows(blob):
    current = {}
    flows = []
    count = 0
    start = end = None
    for ts, frame in packets(blob,max_capture=MAX_CAPTURE):
        if start is None:
            start = ts
        end = ts
        count += 1
        item = ip_transport(frame)
        if not item or item[0] != 6:
            continue
        _,key,data,flags = item
        src,sport,dst,dport = key
        if dport in PORTS and sport not in PORTS:
            canonical, side, port = key,"client",dport
        elif sport in PORTS and dport not in PORTS:
            canonical,side,port = (dst,dport,src,sport),"server",sport
        else:
            continue
        off = 14
        eth = int.from_bytes(frame[12:14],"big")
        while eth in (0x8100,0x88a8):
            eth = int.from_bytes(frame[off+2:off+4],"big")
            off += 4
        tcp = off + (frame[off]&15)*4
        seq = struct.unpack_from("!I",frame,tcp+4)[0]
        win = struct.unpack_from("!H",frame,tcp+14)[0]
        initial = side=="client" and bool(flags&2) and not bool(flags&16)
        f = current.get(canonical)
        if f is None or (initial and (f["syn"]!=seq or f["closed"])):
            if len(flows)>=MAX_SESSIONS:
                raise ValueError("Too many TCP sessions; filter capture")
            f = {"key":canonical,"port":port,"syn":seq if initial else None,
                 "first":ts,"client":[],"server":[],"fin":set(),"closed":False}
            current[canonical] = f
            flows.append(f)
        f[side].append((ts,seq,flags,win,data))
        if flags&1:
            f["fin"].add(side)
        if flags&4 or len(f["fin"])==2:
            f["closed"]=True
    return flows,count,((end-start)/1e9 if start is not None else 0)


def reassemble(records):
    """SYN-anchored, no gap filling. Timestamp when each prefix is available."""
    syns = {s for t,s,f,w,b in records if f&2}
    if len(syns)!=1:
        raise ValueError("Missing or conflicting direction SYN")
    anchor = (next(iter(syns))+1)&MASK
    online = [((s+bool(f&2)-anchor)&MASK,t,b) for t,s,f,w,b in records if b]
    ordered = sorted(online,key=lambda x:(x[0],x[1]))
    data = bytearray()
    ends,times = [],[]
    overlap = 0
    for off,t,b in ordered:
        if off>len(data):
            raise ValueError("TCP gap or implausible sequence offset; no frame inference")
        shared=min(len(b),len(data)-off)
        if data[off:off+shared]!=b[:shared]:
            raise ValueError("Conflicting TCP overlap")
        overlap += shared
        if len(b)>shared:
            data.extend(b[shared:])
            ends.append(len(data))
            times.append(max(t,times[-1]) if times else t)
    return bytes(data),ends,times,{"gap_bytes":0,"overlap_bytes":overlap,
            "backwards_segment_offsets":sum(b[0]<a[0] for a,b in zip(online,online[1:]))}


def parse_records(data,ends,times):
    records=[]
    i=0
    while i<len(data):
        if len(data)-i<56 or data[i:i+4]!=MAGIC:
            raise ValueError("Missing or truncated A31 record header")
        size=struct.unpack_from("<H",data,i+4)[0]
        if size<56 or size>len(data)-i:
            raise ValueError("Invalid/truncated A31 record length")
        fmt=data[i+8:i+12]
        if size==56 and fmt==bytes(4):
            rate,codec,frames=None,None,0
        elif size>56 and fmt[0]==0x22 and fmt[3] in (0,1):
            rate=int.from_bytes(fmt[1:3],"little")
            if rate not in (44100,48000) and not (rate in (4410,4800) and fmt[3]==0):
                raise ValueError("Unvalidated stereo sample-rate marker")
            if fmt[3]==0:
                if (size-56)%4:
                    raise ValueError("Unaligned candidate stereo S16 PCM payload")
                codec,frames="pcm",(size-56)//4
            else:
                codec,frames="mp3",1152
        else:
            raise ValueError("Unvalidated record format; only A31 stereo PCM/MP3 supported")
        seq,sample=struct.unpack_from("<II",data,i+12)
        pos,tick=struct.unpack_from("<QQ",data,i+24)
        complete=times[bisect.bisect_left(ends,i+size)]
        records.append((rate,seq,sample,pos,tick,complete,codec,frames))
        i+=size
    return records


def time_metadata(records,rate):
    seen=set()
    pairs=[]
    for _,_,_,pos,tick,cap,_,_ in records:
        if tick and (pos,tick) not in seen:
            seen.add((pos,tick))
            pairs.append((pos,tick,cap))
    if not pairs:
        return None
    p0,t0,c0 = pairs[0]
    elapsed=[(p-p0)/rate for p,t,c in pairs]
    residual=[(t-t0)/1e6-e*1000 for (p,t,c),e in zip(pairs,elapsed)]
    capture_res=[(c-c0-(t-t0))/1e6 for p,t,c in pairs]
    steps=[b-a for a,b in zip(residual,residual[1:])]
    # Bounded illustrative trend; no absolute timestamps, payload or identifiers.
    idx=sorted({round((len(pairs)-1)*n/10) for n in range(11)})
    return {"unique_nonzero_pairs":len(pairs),
            "candidate_sample_span_s":round(elapsed[-1],6),
            "last_residual_ms":round(residual[-1],6),"residual_ms":stat(residual),
            "positive_residual_jumps_gt_5ms":sum(x>5 for x in steps),
            "max_step_ms":round(max(steps),6) if steps else None,
            "nonincreasing_sample_steps":sum(b[0]<=a[0] for a,b in zip(pairs,pairs[1:])),
            "nonincreasing_time_steps":sum(b[1]<=a[1] for a,b in zip(pairs,pairs[1:])),
            "capture_minus_candidate_clock_last_ms":round(capture_res[-1],6),
            "trend":[{"sample_elapsed_s":round(elapsed[i],4),"residual_ms":round(residual[i],4)} for i in idx]}


def clock_report(f):
    streams={}
    for side in ("client","server"):
        raw,ends,times,_=reassemble(f[side])
        if len(raw)%32:
            raise ValueError("Unexpected clock message length")
        entries={}
        for i in range(0,len(raw),32):
            seq,kind,client,server,res=struct.unpack_from("<IIQQQ",raw,i)
            if res or (side=="client" and (kind!=0 or server!=0)) or (side=="server" and kind!=1):
                raise ValueError("Unexpected candidate clock fields")
            entries.setdefault((seq,client),(times[bisect.bisect_left(ends,i+32)],server))
        streams[side]=entries
    req,rsp=streams["client"],streams["server"]
    common=sorted((k for k in req.keys()&rsp.keys() if rsp[k][0]>=req[k][0]),key=lambda k:req[k][0])
    rtt=[(rsp[k][0]-req[k][0])/1e6 for k in common]
    offset=[(rsp[k][1]-k[1])/1e6-r/2 for k,r in zip(common,rtt)]
    return {"matched":len(common),"capture_rtt_ms":stat(rtt),
            "estimated_offset_change_ms":round(median(offset[-10:])-median(offset[:10]),6) if len(offset)>=20 else None}


def analyze(blob, *, local_timing=False, actual_rate=None):
    if actual_rate not in (None,44100,48000):
        raise ValueError("Actual PCM rate must be 44100 or 48000 Hz")
    flows,count,duration=session_flows(blob)
    sessions=[]
    for f in flows:
        if f["port"]!=26001:
            continue
        row={"session":f"media_{len(sessions)+1}"}
        sessions.append(row)
        try:
            raw,ends,times,recon=reassemble(f["server"])
            records=parse_records(raw,ends,times)
            media=[r for r in records if r[0] is not None]
            meta=[r for r in records if r[0] is None]
            rates={r[0] for r in media}
            if len(rates)!=1:
                raise ValueError("No media or mixed/unvalidated rate")
            declared=rates.pop()
            row["wire_header_rate"]=declared
            if declared in (4410,4800):
                if actual_rate!=declared*10 or any(r[6]!="pcm" for r in media):
                    raise ValueError(f"{declared} Hz marker: explicit actual PCM rate {declared*10} required")
                rate=actual_rate
            else:
                if actual_rate is not None and actual_rate!=declared:
                    raise ValueError("Actual rate conflicts with native header")
                rate=declared
            if local_timing:
                row["_local_first_media_ns"]=media[0][5]
            d=[(b[5]-a[5])/1e6 for a,b in zip(media,media[1:])]
            codec_counts=Counter(r[6] for r in media)
            frame_counts=Counter()
            for r in media:
                frame_counts[r[6]]+=r[7]
            row.update(status="analyzed",sample_rate=rate,wire_header_rate=declared,
                       rate_basis=f"explicit_{rate}_experiment" if declared in (4410,4800) else "native_header",tcp=recon,
                       media_codec=next(iter(codec_counts)) if len(codec_counts)==1 else "mixed",
                       codec_records=dict(codec_counts),
                       candidate_codec_sample_frames=dict(frame_counts),
                       media_records=len(media),metadata_records=len(meta),
                       encoded_duration_s=round(sum(frame_counts.values())/rate,6),
                       media_sample_step_mismatches=sum(
                           ((b[2]-a[2])&MASK)!=a[7] for a,b in zip(media,media[1:])),
                       media_payload_frame_counts=dict(Counter(r[7] for r in media)),
                       media_seq_steps=dict(Counter(b[1]-a[1] for a,b in zip(media,media[1:]))),
                       media_sample_steps=dict(Counter(b[2]-a[2] for a,b in zip(media,media[1:]))),
                       media_capture_span_s=round((media[-1][5]-media[0][5])/1e9,6),
                       media_record_interval_ms=stat(d),
                       zero_receive_window_packets=sum(w==0 for t,s,fl,w,b in f["client"]),
                       all_timing_metadata=time_metadata(records,rate),
                       standalone_timing_metadata=time_metadata(meta,rate))
            # Same two endpoints, preceding clock connection within 2 seconds.
            matches=[c for c in flows if c["port"]==24012 and
                     (c["key"][0],c["key"][2])==(f["key"][0],f["key"][2])
                     and 0<=f["first"]-c["first"]<=2e9]
            if len(matches)==1:
                try:
                    row["candidate_clock"]=clock_report(matches[0])
                except ValueError as exc:
                    row["clock_error"]=str(exc)
        except ValueError as exc:
            row.update(status="not_analyzed",error=str(exc))
    return {"capture_packets":count,"capture_duration_s":round(duration,6),
            "sessions":sessions,"limitations":"Candidate A31 56-byte headers; durations assume 1152 samples/MP3 record or stereo S16 PCM payload bytes/4. 4410/4800 Hz headers require explicit matching actual input rates 44100/48000 Hz; timing uses actual input rate. Codec markers and nanosecond/sample-position fields are not a vendor spec; no decoding or physical PCM verification. Capture RTT is not acoustic latency; receiver output not measured. No raw payload exported."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pcap",type=Path)
    p.add_argument("--actual-rate",type=int,choices=(44100,48000),help="actual input rate for experimental 4410/4800 marker")
    a=p.parse_args()
    if a.pcap.stat().st_size>MAX_CAPTURE:
        p.error("Capture too large (64 MiB limit)")
    print(json.dumps(analyze(a.pcap.read_bytes(),actual_rate=a.actual_rate),indent=2))


if __name__=="__main__":
    main()
