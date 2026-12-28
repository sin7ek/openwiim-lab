"""Read-only, offline DNS questions and TLS ClientHello SNI inventory.

Does not decrypt, retain TCP payloads, capture traffic or contact any host.
"""
import re
import struct
from collections import Counter
from .transport import packets, ip_transport

HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z")
VENDOR = ("linkplay.com","linkplay.co","wiimhome.com","rakoit.com","uyesee.com")
CLOUD = ("cloudfront.net","cloudfront.cn","amazonaws.com","amazonaws.com.cn")

def safe_host(raw):
    try: h=raw.decode("ascii").lower().rstrip(".")
    except UnicodeError: return None
    if len(h)>253 or not HOST.fullmatch(h):return None
    if not any(h==s or h.endswith("."+s) for s in VENDOR+CLOUD):return None
    if ".iot." in h and h.endswith(".amazonaws.com"):
        h="*."+h.split(".",1)[1]
    # Do not expose potentially per-device or opaque deployment identifiers.
    parts=h.split(".")
    for i,part in enumerate(parts):
        if len(part)>24 or re.fullmatch(r"[a-f0-9]{12,}",part):parts[i]="*"
    return ".".join(parts)

def dns_names(data):
    if len(data)<12:return []
    _,flags,qd,_,_,_=struct.unpack_from("!6H",data)
    if flags&0x8000 or not 1<=qd<=16:return []
    pos=12;names=[]
    for _ in range(qd):
        labels=[]
        while pos<len(data):
            size=data[pos];pos+=1
            if size==0:break
            # Refuse compressed query labels rather than follow arbitrary pointers.
            if size>63 or pos+size>len(data) or len(labels)>=32:return names
            labels.append(data[pos:pos+size]);pos+=size
        else:return names
        if pos+4>len(data):return names
        pos+=4
        host=safe_host(b".".join(labels))
        if host:names.append(host)
    return names

def tls_names(data):
    # Complete, single-segment TLS handshake record; ignore fragmented hello.
    if len(data)<9 or data[0]!=22 or data[1]!=3 or data[5]!=1:return []
    record_len=int.from_bytes(data[3:5],"big")
    size=int.from_bytes(data[6:9],"big")
    end=9+size
    if end>5+record_len or end>len(data) or record_len>18432 or end<44:return []
    pos=43
    pos+=1+data[pos] # session ID
    if pos+2>end:return []
    pos+=2+int.from_bytes(data[pos:pos+2],"big") # cipher suites
    if pos>=end:return []
    pos+=1+data[pos] # compression methods
    if pos+2>end:return []
    ext_end=pos+2+int.from_bytes(data[pos:pos+2],"big");pos+=2
    if ext_end!=end:return []
    names=[]
    while pos+4<=ext_end:
        kind,length=struct.unpack_from("!HH",data,pos);pos+=4
        stop=pos+length
        if stop>ext_end:return []
        if kind==0 and length>=2:
            if pos+2+int.from_bytes(data[pos:pos+2],"big")!=stop:return []
            cursor=pos+2
            while cursor+3<=stop:
                typ=data[cursor];n=int.from_bytes(data[cursor+1:cursor+3],"big");cursor+=3
                if cursor+n>stop:return []
                if typ==0:
                    host=safe_host(data[cursor:cursor+n])
                    if host:names.append(host)
                cursor+=n
        pos=stop
    return names

def analyze(blob):
    seen=Counter();count=0
    for _,frame in packets(blob):
        count+=1
        item=ip_transport(frame)
        if not item:continue
        proto,key,data,_=item
        if proto==17 and key[3]==53:
            for host in dns_names(data):seen[(host,"dns_query")]+=1
        elif proto==6 and key[3]==443:
            for host in tls_names(data):seen[(host,"tls_sni")]+=1
    rows={}
    for (host,method),n in seen.items():
        row=rows.setdefault(host,{"host":host,"dns_queries":0,"tls_client_hellos":0,
                                 "classification":"OTA candidate" if "ota" in host else "Vendor/cloud; purpose unknown"})
        row["dns_queries" if method=="dns_query" else "tls_client_hellos"]=n
    return {"packet_count":count,"hosts":sorted(rows.values(),key=lambda x:x["host"]),
            "limitations":"IPv4 Ethernet PCAP only; UDP DNS questions and complete TCP TLS ClientHello SNI only; no reassembly, encrypted DNS, ECH, URLs, credentials or decryption. Host visibility does not prove a firmware download."}
