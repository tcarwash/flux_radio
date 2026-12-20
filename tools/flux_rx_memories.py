"""Offline RX-only projection of existing Flux memory packs / CHIRP rows.

FRM1 is a compact wide-FM receive view, not a replacement for .fluxmem
or the native K6 channel format. Original source rows are never mutated.
No radio operations or physical storage ID assignment.
"""
import struct
import zlib
from k6_memories import normalize,hz

RANGES={
    "uv21-v006":((108000000,174000000),(220000000,260000000),(400000000,520000000)),
    # Existing native K6 channel codec receive range, not calibration proof.
    "k6-fd6818":((16000000,560000000),(740000000,999999990)),
    "k6-fd6818b":((16000000,560000000),(740000000,999999990)),
}
LIMIT=1000
RECORD=struct.Struct("<IHBB12s")
HEADER=struct.Struct("<4sHHI")

def project(rows,target):
    if target not in RANGES:
        raise ValueError("unknown target")
    if not isinstance(rows,list) or len(rows)>LIMIT:
        raise ValueError("maximum 1000 source channels")
    body=bytearray()
    admitted=[];rejected=[]
    for index,row in enumerate(rows):
        try:
            if not isinstance(row,dict):
                raise ValueError("expected channel object")
            r=normalize(row)
            f=hz(r["Frequency"])
            if not any(lo<=f<=hi for lo,hi in RANGES[target]):
                raise ValueError("outside target receive range")
            if r["Mode"]!="FM":
                raise ValueError("only wide FM is admitted by this RX view")
            if r["Tone"] not in ("","Tone"):
                raise ValueError("receive tone decoding not admitted")
            name=r["Name"].encode("ascii")
            if len(name)>12 or any(c<32 or c>126 for c in name):
                raise ValueError("name must be at most 12 printable ASCII bytes")
            if r["Skip"] not in ("","S"):
                raise ValueError("unsupported scan skip mode")
            body.extend(RECORD.pack(f,index,int(r["Skip"]=="S"),0,name.ljust(12,b"\0")))
            admitted.append({"source_index":index,"hz":f,"name":r["Name"],
                "tx_omitted":r["Duplex"]!="off","tx_tone_omitted":r["Tone"]=="Tone"})
        except (ValueError,TypeError,ArithmeticError) as exc:
            rejected.append({"source_index":index,"reason":str(exc)})
    return HEADER.pack(b"FRM1",len(admitted),RECORD.size,zlib.crc32(body))+body,{
        "target":target,"rx_only":True,"installable":False,
        "admitted":admitted,"rejected":rejected,
    }

def decode(data,target):
    if target not in RANGES or len(data)<HEADER.size:
        raise ValueError("invalid target or header")
    magic,count,size,crc=HEADER.unpack_from(data)
    body=data[HEADER.size:]
    if magic!=b"FRM1" or size!=RECORD.size or count>LIMIT or len(body)!=count*size or zlib.crc32(body)!=crc:
        raise ValueError("invalid RX memory view")
    result=[];prev=-1
    for f,index,skip,reserved,raw in RECORD.iter_unpack(body):
        name,_,padding=raw.partition(b"\0")
        if (not any(lo<=f<=hi for lo,hi in RANGES[target]) or
            not prev<index<LIMIT or skip>1 or reserved or any(padding) or
            any(c<32 or c>126 for c in name)):
            raise ValueError("invalid RX memory record")
        result.append({"hz":f,"source_index":index,"skip":bool(skip),"name":name.decode("ascii")})
        prev=index
    return result
