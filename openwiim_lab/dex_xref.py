"""Static DEX references for WMRM interoperability research.

No APK execution, arbitrary string export, decryption or secret recovery.
Only instruction-boundary-resolved references; not a runtime call graph.
"""
import argparse
from collections import Counter, defaultdict, deque
import json
import re
import struct
import zipfile

from .protocol_analyzer import apk_inventory, INDICATOR_RE, MAX_STRINGS

MAX_METHODS = 300000
MAX_EDGES = 1500000
MAX_CODE_UNITS = 18000000
MAX_HOPS = 3
MAX_REPORT = 100
MAX_GROUP_ROOTS = 512
MAX_NEIGHBORHOOD = 20000
OBSERVED_PORTS = {18004,18008,24012,25012,26001,26002}
# Standard DEX 035–039 opcodes; reserved/optimized opcodes are rejected.
WIDTH = {}
for size, spans in {
    1: [(0x01,0x01),(0x04,0x04),(0x07,0x07),(0x0a,0x12),(0x1d,0x1e),
        (0x21,0x21),(0x27,0x28),(0x7b,0x8f),(0xb0,0xcf)],
    2: [(0x02,0x02),(0x05,0x05),(0x08,0x08),(0x13,0x13),(0x15,0x16),
        (0x19,0x1a),(0x1c,0x1c),(0x1f,0x20),(0x22,0x23),(0x29,0x29),
        (0x2d,0x3d),(0x44,0x6d),(0x90,0xaf),(0xd0,0xe2),(0xfe,0xff)],
    3: [(0x03,0x03),(0x06,0x06),(0x09,0x09),(0x14,0x14),(0x17,0x17),
        (0x1b,0x1b),(0x24,0x26),(0x2a,0x2c),(0x6e,0x72),(0x74,0x78),
        (0xfc,0xfd)],
    4: [(0xfa,0xfb)],
    5: [(0x18,0x18)],
}.items():
    for lo,hi in spans:
        WIDTH.update((op,size) for op in range(lo,hi+1))

GROUP = {
    "wmrm": re.compile(rb"(?i)\bwmrm(?:_version|_sub_ver|_capability)?\b"),
    "join": re.compile(rb"(?i)SearchGroup|JoinGroupMaster|JoinGroup|ConnectMasterAp"),
    "group_control": re.compile(rb"(?i)multiroom:|getSlaveList|setSlaveList"),
}
CRYPTO = {k: INDICATOR_RE[k] for k in ("des","blowfish","tea","aes")}

def uleb(data,pos):
    value=0
    for i in range(5):
        if pos>=len(data): raise ValueError("Truncated ULEB128")
        b=data[pos];pos+=1
        value |= (b&127) << (7*i)
        if b<128:
            if value>0xffffffff: raise ValueError("ULEB128 overflow")
            return value,pos
    raise ValueError("ULEB128 overflow")

def instruction_refs(units):
    """Yield (kind, index) from actual code units; skip inline payloads."""
    pos=0
    n=len(units)
    while pos<n:
        word=units[pos];op=word&255
        if not op:
            if word==0: size=1
            elif word in (0x100,0x200,0x300):
                if pos%2 or pos+2>n: raise ValueError("Invalid payload alignment")
                count=units[pos+1]
                if word==0x100: size=4+2*count
                elif word==0x200: size=2+4*count
                else:
                    if pos+4>n or count not in (1,2,4,8): raise ValueError("Invalid array payload")
                    rows=units[pos+2] | units[pos+3]<<16
                    size=4+(count*rows+1)//2
            else: raise ValueError("Unknown pseudo-opcode")
        else:
            size=WIDTH.get(op)
            if not size: raise ValueError("Unsupported opcode")
        if pos+size>n: raise ValueError("Truncated instruction")
        if op in (0x13,0x16,0x14,0x17,0x18):
            value=units[pos+1]
            if op in (0x14,0x17,0x18): value |= units[pos+2]<<16
            if op==0x18: value |= units[pos+3]<<32 | units[pos+4]<<48
            if value in OBSERVED_PORTS: yield "port",value
        if op==0x1a: yield "string",units[pos+1]
        elif op==0x1b: yield "string",units[pos+1]|units[pos+2]<<16
        elif op in range(0x6e,0x73) or op in range(0x74,0x79) or op in (0xfa,0xfb):
            yield "method",units[pos+1]
        elif op in (0xfc,0xfd): yield "custom",0
        pos+=size

class Dex:
    def __init__(self,data):
        self.data=data
        if len(data)<112 or data[:8] not in [b"dex\n"+v+b"\x00" for v in (b"035",b"037",b"038",b"039")]:
            raise ValueError("Unsupported DEX")
        if struct.unpack_from("<III",data,32)!=(len(data),112,0x12345678):
            raise ValueError("Unsupported DEX layout")
        self.strings=[]
        for (off,) in self.table(56,"<I",MAX_STRINGS):
            if off<112 or off>=len(data): raise ValueError("Invalid string offset")
            _,pos=uleb(data,off)
            end=data.find(b"\x00",pos,min(len(data),pos+4096))
            self.strings.append(data[pos:end] if end!=-1 else b"")
        self.types=[self.strings[i] for (i,) in self.table(64,"<I",65536)]
        self.protos=[]
        for _,ret,off in self.table(72,"<III",65536):
            params=()
            if off:
                n=self.u32(off)
                if n>1024 or off+4+2*n>len(data): raise ValueError("Invalid prototype")
                params=tuple(self.types[i] for (i,) in struct.iter_unpack("<H",data[off+4:off+4+2*n]))
            self.protos.append((self.types[ret],params))
        self.methods=[(self.types[owner],self.strings[name],self.protos[proto])
                      for owner,proto,name in self.table(88,"<HHI",65536)]
        self.classes=list(self.table(96,"<8I",65536))
        self.group={i:{k for k,p in GROUP.items() if p.search(s)} for i,s in enumerate(self.strings)}
        self.group={i:x for i,x in self.group.items() if x}
        self.crypto={i:{k for k,p in CRYPTO.items() if p.fullmatch(s)} for i,s in enumerate(self.strings)}
        self.crypto={i:x for i,x in self.crypto.items() if x}

    def table(self,offset,fmt,limit):
        n,off=struct.unpack_from("<II",self.data,offset)
        size=struct.calcsize(fmt)
        if n>limit or (n and off<112) or off+n*size>len(self.data):
            raise ValueError("Invalid DEX table")
        return struct.iter_unpack(fmt,self.data[off:off+n*size])

    def u32(self,off):
        if off<112 or off+4>len(self.data): raise ValueError("Invalid offset")
        return struct.unpack_from("<I",self.data,off)[0]

    def definitions(self):
        for row in self.classes:
            class_idx,off=row[0],row[6]
            if not off: continue
            if off<112 or off>=len(self.data): raise ValueError("Invalid class data")
            counts=[]
            for _ in range(4):
                n,off=uleb(self.data,off);counts.append(n)
            if sum(counts)>MAX_METHODS: raise ValueError("Class member limit")
            for _ in range(sum(counts[:2])):
                _,off=uleb(self.data,off);_,off=uleb(self.data,off)
            for n in counts[2:]:
                idx=0
                for _ in range(n):
                    diff,off=uleb(self.data,off);idx+=diff
                    access,off=uleb(self.data,off)
                    code,off=uleb(self.data,off)
                    key=self.methods[idx]
                    if key[0]!=self.types[class_idx]: raise ValueError("Invalid method owner")
                    yield key,access,code

    def scan(self,graph):
        units_total=0
        counts=Counter()
        for key,access,code in self.definitions():
            if key in graph.defined: raise ValueError("Duplicate method definition")
            graph.defined.add(key)
            if len(graph.defined)>MAX_METHODS: raise ValueError("Method limit")
            counts["definitions"]+=1
            if not code:
                if access&0x100: graph.native.add(key)
                continue
            if code%4 or code<112 or code+16>len(self.data): raise ValueError("Invalid code offset")
            n=self.u32(code+12)
            units_total+=n
            if units_total>MAX_CODE_UNITS or code+16+2*n>len(self.data): raise ValueError("Invalid code extent")
            counts["code_methods"]+=1
            calls=set();groups=set();algorithms=set();ports=set()
            try:
                units=struct.unpack_from(f"<{n}H",self.data,code+16)
                for kind,idx in instruction_refs(units):
                    if kind=="string":
                        if idx>=len(self.strings): raise ValueError("Invalid string reference")
                        groups.update(self.group.get(idx,()))
                        algorithms.update(self.crypto.get(idx,()))
                    elif kind=="method":
                        calls.add(self.methods[idx])
                    elif kind=="port": ports.add(idx)
                    else:
                        counts["custom_invoke_sites"]+=1
            except (ValueError,IndexError):
                counts["unparsed_code_methods"]+=1
                continue
            graph.edges[key]=calls
            graph.edge_count+=len(calls)
            if graph.edge_count>MAX_EDGES: raise ValueError("Call edge limit")
            if groups: graph.groups[key]=groups
            if algorithms: graph.algorithms[key]=algorithms
            if ports: graph.ports[key]=ports
        return dict(counts)

def crypto_kind(key):
    owner,name,_=key
    if owner==b"Ljavax/crypto/Cipher;":
        return "javax_cipher" if name in (b"getInstance",b"init",b"doFinal",b"update") else None
    if owner.startswith(b"Ljavax/crypto/"):
        return "javax_other" if name in (b"getInstance",b"generateSecret",b"doFinal",b"init") else None
    if owner.startswith(b"Ljcifs/") and re.search(rb"(?i)des|crypto|cipher",owner):
        return "jcifs_crypto"
    if b"/crypto/" in owner and re.search(rb"(?i)engine|cipher|des|blowfish|tea",owner):
        return "other_crypto"
    return None

def transport_kind(key):
    owner,name,_=key
    if owner.startswith(b"Lokhttp3/") and name in (b"newCall",b"execute",b"enqueue"):
        return "http_client"
    if owner in (b"Ljava/net/HttpURLConnection;",b"Ljavax/net/ssl/HttpsURLConnection;",b"Ljava/net/URL;") and name in (b"connect",b"openConnection",b"getInputStream",b"getOutputStream"):
        return "http_or_url"
    if owner==b"Ljava/net/DatagramSocket;" and name in (b"send",b"receive"):
        return "udp_socket"
    if owner in (b"Ljava/net/Socket;",b"Ljava/nio/channels/SocketChannel;") and name in (b"connect",b"getOutputStream",b"getInputStream",b"write",b"read"):
        return "tcp_socket"
    return None

def namespace(key):
    owner=key[0]
    for prefix,label in [(b"Lcom/linkplay/","linkplay"),(b"Ljcifs/","jcifs"),
                         (b"Lorg/conscrypt/","conscrypt"),(b"Ljavax/crypto/","javax_crypto"),
                         (b"Lcom/wifiaudio/","wifiaudio"),(b"Lorg/bouncycastle/","bouncycastle"),
                         (b"Lcom/amazonaws/","aws"),(b"Lcom/hierynomus/","smb")]:
        if owner.startswith(prefix): return label
    return "other"

def symbol(key):
    # Method and class symbols, not string constants or implementation.
    owner,name,_=key
    return (owner+b"->"+name).decode("ascii","replace")[:256]

class Graph:
    def __init__(self):
        self.defined=set(); self.native=set(); self.edges={};self.groups={};self.algorithms={}
        self.edge_count=0; self.scans=[]; self.ports={}

    def scan(self,data):
        result=Dex(data).scan(self);self.scans.append(result)
        return result

    def report(self):
        def indexed(classify):
            result={}
            for key,calls in self.edges.items():
                matches={(target,kind) for target in calls if (kind:=classify(target))}
                if matches: result[key]=matches
            return result
        direct_crypto=indexed(crypto_kind)
        direct_transport=indexed(transport_kind)
        if len(self.groups)>MAX_GROUP_ROOTS: raise ValueError("Group root limit")
        group_report=[]
        for root,tags in sorted(self.groups.items()):
            # Exact target identity, not dynamic dispatch. BFS to implementation
            # methods that themselves reference crypto APIs.
            queue=deque([(root,[root])]); seen={root}; found={}; transport={}; native=set(); truncated=False
            while queue:
                current,path=queue.popleft()
                for target,kind in sorted(direct_crypto.get(current,())):
                    found.setdefault(kind,{"depth":len(path),"path":[symbol(x) for x in path+[target]]})
                for target,kind in sorted(direct_transport.get(current,())):
                    transport.setdefault(kind,{"depth":len(path),"path":[symbol(x) for x in path+[target]]})
                for target in sorted(self.edges.get(current,())):
                    if target in self.native: native.add(symbol(target))
                    if len(path)<MAX_HOPS and target in self.edges and target not in seen:
                        if len(seen)>=MAX_NEIGHBORHOOD:
                            truncated=True
                            continue
                        seen.add(target);queue.append((target,path+[target]))
            group_report.append({"method":symbol(root),"namespace":namespace(root),"tags":sorted(tags),
                                 "direct_crypto_kinds":sorted({kind for _,kind in direct_crypto.get(root,())}),
                                 "bounded_crypto_paths":found,"bounded_transport_paths":transport,
                                 "native_targets":sorted(native)[:20], "neighborhood_truncated":truncated})
        return {"dex_scans":self.scans,"defined_methods":len(self.defined),
                "native_declarations":len(self.native),"distinct_call_edges":self.edge_count,
                "group_literal_methods":len(group_report),
                "group_method_tag_counts":dict(Counter(t for x in group_report for t in x["tags"])),
                "group_direct_crypto_methods":sum(bool(x["direct_crypto_kinds"]) for x in group_report),
                "group_bounded_crypto_methods":sum(bool(x["bounded_crypto_paths"]) for x in group_report),
                "group_methods_with_native_targets":sum(bool(x["native_targets"]) for x in group_report),
                "group_bounded_transport_methods":sum(bool(x["bounded_transport_paths"]) for x in group_report),
                "group_neighborhoods_truncated":sum(x["neighborhood_truncated"] for x in group_report),
                "group_methods":group_report[:MAX_REPORT],
                "group_report_truncated":len(group_report)>MAX_REPORT,
                "observed_port_constant_method_counts":dict(Counter(p for ports in self.ports.values() for p in ports)),
                "port_constant_methods_with_direct_socket_reference":[
                    {"method":symbol(k),"ports":sorted(ports),"also_group_literal":k in self.groups}
                    for k,ports in sorted(self.ports.items()) if any(kind in ("udp_socket","tcp_socket") for _,kind in direct_transport.get(k,()))][:MAX_REPORT],
                "algorithm_literal_methods_by_namespace":dict(Counter(namespace(k)+":"+tag for k,tags in self.algorithms.items() for tag in tags)),
                "algorithm_literal_methods": [{"method":symbol(k),"tags":sorted(v),
                                                "direct_crypto":sorted({kind for _,kind in direct_crypto.get(k,())})}
                                               for k,v in sorted(self.algorithms.items())][:MAX_REPORT],
                "algorithm_report_truncated":len(self.algorithms)>MAX_REPORT,
                "limitations":["String references selected by fixed group/algorithm patterns. No literal values exported.",
                    "Exact invoke targets across DEX files only, not virtual dispatch resolution, reflection, JNI implementation, reachability or data-flow.",
                    "Paths have at most three invocation edges including final crypto call; co-occurrence or a short path does not establish protocol encryption.",
                    "Transport paths use fixed Java/OkHttp socket and HTTP API indicators, not network traces. Numeric constants matching observed ports need not be ports; register-computed or string-derived values are not covered.",
                    "Native targets list declared JNI methods within the visited neighborhood, not native execution.",
                    "Methods with malformed/unsupported instructions are omitted and counted. APK not executed."]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk")
    args=parser.parse_args()
    graph=Graph()
    try:
        apk_inventory(args.apk,dex_reader=graph.scan,native_reader=None)
        result=graph.report()
    except (OSError,ValueError,IndexError,struct.error,zipfile.BadZipFile,RuntimeError,NotImplementedError):
        parser.error("Cannot analyze DEX input; check format and resource limits.")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
