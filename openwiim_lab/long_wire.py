"""Bounded streaming verification of V5/V6 classic Ethernet PCAPs.

Never loads a whole capture or reconstructs a giant TCP byte array. Exact
payload hash/sequence checks across all records; sampled cross-peer timing.
"""
import hashlib
import heapq
import struct
from . import master_wire, multi_wire, pcm_matrix
from .transport import ip_transport

WINDOW=2*1024*1024
MAX_CAPTURE=1_200_000_000
STRIDE=64
RATE=48000


def packets(path):
    if path.stat().st_size>MAX_CAPTURE:raise ValueError("Long capture limit exceeded")
    formats={b"\xd4\xc3\xb2\xa1":("<",10**6),b"\xa1\xb2\xc3\xd4":(">",10**6),
             b"\x4d\x3c\xb2\xa1":("<",10**9),b"\xa1\xb2\x3c\x4d":(">",10**9)}
    with path.open("rb") as f:
        h=f.read(24)
        if len(h)!=24 or h[:4] not in formats:raise ValueError("Expected classic PCAP")
        order,unit=formats[h[:4]]
        major,minor,_,_,snap,link=struct.unpack_from(order+"HHIIII",h,4)
        if (major,minor,link)!=(2,4,1) or not snap:raise ValueError("Expected Ethernet PCAP 2.4")
        while header:=f.read(16):
            if len(header)!=16:raise ValueError("Truncated PCAP record")
            sec,frac,size,original=struct.unpack(order+"IIII",header)
            if not 0<size<=min(snap,262144) or size!=original or frac>=unit:
                raise ValueError("Truncated or invalid packet")
            data=f.read(size)
            if len(data)!=size:raise ValueError("Truncated PCAP packet")
            yield sec*10**9+frac*(10**9//unit),data


class Stream:
    def __init__(self,accept,max_bytes):
        self.accept=accept;self.max_bytes=max_bytes
        self.anchor=None;self.end=0;self.base=0;self.history=bytearray()
        self.pending=[];self.pending_bytes=0;self.serial=0
        self.overlap=0;self.backwards=0;self.previous=None;self.time=0

    def feed(self,seq,flags,data,ts):
        if flags&2:
            anchor=(seq+1)&master_wire.MASK
            if self.anchor is not None and anchor!=self.anchor:raise ValueError("Conflicting media SYN")
            self.anchor=anchor
        if not data:return
        if self.anchor is None:raise ValueError("Media SYN not captured")
        off=(seq+bool(flags&2)-self.anchor)&master_wire.MASK
        if off+len(data)>self.max_bytes:raise ValueError("Media offset beyond test bound")
        if self.previous is not None and off<self.previous:self.backwards+=1
        self.previous=off
        if off>self.end:
            if off-self.end>WINDOW or self.pending_bytes+len(data)>WINDOW or len(self.pending)>=8192:
                raise ValueError("TCP gap exceeds bounded reorder window")
            self.serial+=1;heapq.heappush(self.pending,(off,self.serial,ts,data));self.pending_bytes+=len(data)
            return
        self.append(off,data,ts)
        while self.pending and self.pending[0][0]<=self.end:
            i,_,t,b=heapq.heappop(self.pending);self.pending_bytes-=len(b);self.append(i,b,t)

    def append(self,off,data,ts):
        if off<self.base:raise ValueError("TCP overlap exceeds retained history; not verified")
        shared=min(len(data),self.end-off)
        if self.history[off-self.base:off-self.base+shared]!=data[:shared]:
            raise ValueError("Conflicting TCP overlap")
        self.overlap+=shared
        fresh=data[shared:]
        if fresh:
            self.history.extend(fresh);self.end+=len(fresh)
            self.time=max(self.time,ts)
            self.accept(fresh,self.time)
            if len(self.history)>2*WINDOW:
                cut=len(self.history)-WINDOW;del self.history[:cut];self.base+=cut

    def finish(self):
        if self.anchor is None or self.pending:raise ValueError("Missing SYN or unresolved TCP gap")
        return {"gap_bytes":0,"overlap_bytes":self.overlap,"backwards_segment_offsets":self.backwards}


def inspect(path,route,master,expected_frames,report):
    if not 0<expected_frames<=RATE*3600:raise ValueError("Long duration out of range")
    frame_limit=expected_frames//1024
    digest=hashlib.sha256();prefix=bytearray();buf=bytearray()
    media_count=meta_count=0;timing={};metadata={};meta_records=[]
    intervals=[];minute_intervals={};previous=None;last_sample=None;last_meta=None;last_bucket=None
    def accept(data,ts):
        nonlocal media_count,meta_count,previous,last_sample,last_meta,last_bucket
        buf.extend(data)
        pos=0
        while len(buf)-pos>=56:
            if buf[pos:pos+4]!=master_wire.MAGIC or buf[pos+6:pos+8]!=bytes(2):raise ValueError("Invalid A31 record magic")
            size=struct.unpack_from("<H",buf,pos+4)[0]
            if size not in (56,4152):raise ValueError("Invalid PCM record size")
            if len(buf)-pos<size:break
            fmt=buf[pos+8:pos+12]
            seq,sample=struct.unpack_from("<II",buf,pos+12)
            candidate,tick=struct.unpack_from("<QQ",buf,pos+24)
            if size==4152:
                if fmt!=bytes([0x22])+struct.pack("<H",route["wire_rate"])+b"\0" or seq!=media_count or sample!=media_count*1024 or media_count>=frame_limit:
                    raise ValueError("Unexpected PCM marker/sequence/sample position")
                payload=buf[pos+56:pos+size]
                digest.update(payload)
                if len(prefix)<8*RATE*4:prefix.extend(payload[:8*RATE*4-len(prefix)])
                if previous is not None:
                    dt=(ts-previous)/1e6
                    intervals.append(dt)
                    minute_intervals.setdefault(sample//(RATE*60),[]).append(dt)
                previous=ts
                if media_count%STRIDE==0:timing[sample]=ts
                last_sample=(sample,ts)
                media_count+=1
            else:
                if fmt!=bytes(4):raise ValueError("Invalid metadata format")
                meta_count+=1
                if meta_count>frame_limit*4+10000:raise ValueError("Excessive metadata")
            if tick:
                # Match identical candidate sample positions on all receivers.
                # Keep the first position in each stride bucket and the last
                # candidate for each stream. Exact payload verification is not sampled.
                last_meta=(candidate,tick,ts)
                bucket=candidate//(1024*STRIDE)
                if bucket!=last_bucket:
                    last_bucket=bucket
                    metadata[candidate]=tick
                    if not meta_records or meta_records[-1][3:5]!=(candidate,tick):
                        meta_records.append((None,0,0,candidate,tick,ts,None,0))
            pos+=size
        if pos:del buf[:pos]
    stream=Stream(accept,expected_frames*4+frame_limit*56*5+1_000_000)
    peer_port=None;client_syn=None;count=zero=0;server_closed=False
    for ts,frame in packets(path):
        count+=1
        item=ip_transport(frame)
        if not item or item[0]!=6:continue
        _,(src,sport,dst,dport),data,flags=item
        server=src==master and dst==route["ip"] and sport==26001
        client=dst==master and src==route["ip"] and dport==26001
        if not server and not client:continue
        port=dport if server else sport
        if peer_port is None:peer_port=port
        if port!=peer_port:raise ValueError("Multiple media connections")
        off=14;eth=int.from_bytes(frame[12:14],"big")
        while eth in (0x8100,0x88a8):
            eth=int.from_bytes(frame[off+2:off+4],"big");off+=4
        tcp=off+(frame[off]&15)*4
        seq=struct.unpack_from("!I",frame,tcp+4)[0]
        if client:
            if flags&2 and not flags&16:
                if client_syn is not None and (client_syn!=seq or server_closed):raise ValueError("Media reconnect")
                client_syn=seq
            zero+=struct.unpack_from("!H",frame,tcp+14)[0]==0
        else:
            if server_closed and flags&2:raise ValueError("Media reconnect")
            stream.feed(seq,flags,data,ts)
            if flags&5:server_closed=True
    tcp=stream.finish()
    if buf:raise ValueError("Incomplete final media record")
    if last_sample:timing[last_sample[0]]=last_sample[1]
    if last_meta:
        p,t,ts=last_meta
        metadata[p]=t
        if not meta_records or meta_records[-1][3:5]!=(p,t):meta_records.append((None,0,0,p,t,ts,None,0))
    actual=digest.hexdigest()
    settings=report["settings"]
    diagnostic=(multi_wire.check_diagnostic(prefix,route["pair"],settings)
                if settings.get("source","test")=="test" else None)
    if diagnostic is None:
        matrix=pcm_matrix.validate(settings["matrix"])[route["pair"]]
        source_ok=report.get("input",{}).get("complete") is True
    else:
        matrix=diagnostic["matrix"];source_ok=diagnostic["verified"]
    result=dict(pair=route["pair"],channels=route["channels"],role=route["role"],ip=route["ip"],
        frames=media_count*1024,expected_frames=expected_frames,wire_header_rate=route["wire_rate"],
        payload_sha256=actual,expected_sha256=route["expected_sha256"],media_records=media_count,
        metadata_records=meta_count,verified=media_count==frame_limit and expected_frames%1024==0 and
        actual==route["expected_sha256"] and source_ok and route.get("matrix")==matrix,
        tcp=tcp,capture_packets=count,record_interval_ms=master_wire.stat(intervals),
        zero_receive_window_packets=zero,timing_metadata=master_wire.time_metadata(meta_records,RATE),
        matrix=route.get("matrix"),
        minute_record_interval_ms=[{"minute":m+1,"intervals":len(v),"stats":master_wire.stat(v)} for m,v in sorted(minute_intervals.items())],
        timing_sampling_stride=STRIDE,timing_note="All PCM records and payload bytes verified; cross-peer capture timing and candidate metadata sampled.")
    if diagnostic is not None:result["diagnostic_routing"]=diagnostic
    return result,timing,metadata
