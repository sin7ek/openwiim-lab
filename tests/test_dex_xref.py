import struct
import unittest

from openwiim_lab.dex_xref import Dex, Graph, instruction_refs, uleb


def enc(n):
    out=bytearray()
    while n>=128:
        out.append((n&127)|128); n>>=7
    out.append(n)
    return bytes(out)


def synthetic_dex():
    # One own class, two methods, one external Cipher method. No real APK code.
    strings=[b"Llab/Example;",b"Ljavax/crypto/Cipher;",b"V",b"root",b"helper",
             b"doFinal",b"WMRM",b"DES",b"not-exported"]
    buf=bytearray(112)
    buf[:8]=b"dex\n039\0"
    def table(header, fmt, rows):
        struct.pack_into("<II",buf,header,len(rows),len(buf))
        for row in rows: buf.extend(struct.pack(fmt,*row))
    str_off=len(buf)
    table(56,"<I",[(0,)]*len(strings))
    table(64,"<I",[(0,),(1,),(2,)])
    table(72,"<III",[(2,2,0)])
    table(88,"<HHI",[(0,0,3),(0,0,4),(1,0,5)])
    class_off=len(buf)
    table(96,"<8I",[(0,0,0xffffffff,0,0xffffffff,0,0,0)])
    for i,s in enumerate(strings):
        struct.pack_into("<I",buf,str_off+4*i,len(buf))
        buf.extend(enc(len(s))+s+b"\0")
    def code(units):
        while len(buf)%4: buf.append(0)
        off=len(buf)
        buf.extend(struct.pack("<HHHHII",1,0,0,0,0,len(units)))
        buf.extend(struct.pack(f"<{len(units)}H",*units))
        return off
    root=code([0x1a,6,0x71,1,0,0x0e])
    helper=code([0x1a,7,0x71,2,0,0x0e])
    struct.pack_into("<I",buf,class_off+24,len(buf))
    buf.extend(b"\0\0\x02\0"+enc(0)+enc(9)+enc(root)+enc(1)+enc(9)+enc(helper))
    struct.pack_into("<III",buf,32,len(buf),112,0x12345678)
    return bytes(buf)


class DexXrefTest(unittest.TestCase):
    def test_instruction_boundaries_and_inline_payload(self):
        # const-wide embeds a fake invoke opcode inside its operands.
        self.assertEqual(list(instruction_refs([0x18,0x71,0x1a,3,4,0x1b,1,1,0x0e])),
                         [("string",65537)])
        # array-data payload contains fake const-string; skipped.
        self.assertEqual(list(instruction_refs([0x300,2,2,0,0x1a,0x71,0x71,4,0,0x0e])),
                         [("method",4)])

    def test_port_constants_only_at_instruction_boundaries(self):
        # A const/16, const/32 and literal encoded inside const-wide.
        self.assertEqual(list(instruction_refs([0x13,25012,0x14,26001,0,0x18,1,25012,0,0])),
                         [("port",25012),("port",26001)])
    
    def test_invalid_instruction(self):
        for units in ([0x71,1],[0x73],[0x300,2,10,0],[0,0x200,0]):
            with self.assertRaises(ValueError): list(instruction_refs(units))

    def test_end_to_end_dex(self):
        graph=Graph()
        stats=graph.scan(synthetic_dex())
        self.assertEqual(stats["definitions"],2)
        self.assertEqual(stats["code_methods"],2)
        report=graph.report()
        self.assertEqual(report["group_literal_methods"],1)
        self.assertEqual(report["group_direct_crypto_methods"],0)
        self.assertEqual(report["group_bounded_crypto_methods"],1)
        path=report["group_methods"][0]["bounded_crypto_paths"]["javax_cipher"]
        self.assertEqual(path["depth"],2)
        self.assertEqual(path["path"][-1],"Ljavax/crypto/Cipher;->doFinal")
        self.assertEqual(report["algorithm_literal_methods_by_namespace"],{"other:des":1})
        self.assertNotIn("not-exported",str(report))

    def test_invalid_dex_and_uleb(self):
        with self.assertRaises(ValueError): Dex(b"bad")
        with self.assertRaises(ValueError): uleb(b"\xff"*5,0)

    def test_transport_reference(self):
        graph=Graph()
        proto=(b"V",())
        a=(b"Llab/A;",b"join",proto)
        b=(b"Lokhttp3/Call;",b"enqueue",proto)
        graph.edges[a]={b};graph.groups[a]={"join"}
        self.assertEqual(graph.report()["group_bounded_transport_methods"],1)
        self.assertEqual(graph.report()["group_methods"][0]["bounded_transport_paths"]["http_client"]["depth"],1)
