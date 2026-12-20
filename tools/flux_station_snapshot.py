"""Offline FVS1 portable RX station snapshot. No device/native-bank I/O."""
import struct
import zlib
from flux_rx_memories import RANGES

BODY=struct.Struct("<4sIIIBBH")
SIZE=BODY.size+4
# Explicit intersection of existing native UI domains; no rounding.
LIGHTS={"k6-fd6818":(0,5,10,15,20),"k6-fd6818b":(0,5,10,15,20),
        "uv21-v006":(0,30,60,120)}
STEPS=(5000,10000,25000)

def validate(s,target):
    if target not in RANGES:
        raise ValueError("unknown target")
    if set(s)!={"vfo_a_hz","vfo_b_hz","step_hz","active","light_seconds"}:
        raise ValueError("unknown or missing snapshot field")
    for k in ("vfo_a_hz","vfo_b_hz"):
        if type(s[k]) is not int or not any(a<=s[k]<=b for a,b in RANGES[target]):
            raise ValueError(f"{k} outside target receive range")
    if type(s["step_hz"]) is not int or s["step_hz"] not in STEPS:
        raise ValueError("unsupported shared tuning step")
    if type(s["active"]) is not int or s["active"] not in (0,1):
        raise ValueError("invalid active VFO")
    light=s["light_seconds"]
    if light is not None and (type(light) is not int or light not in LIGHTS[target]):
        raise ValueError("unsupported target backlight duration")

def encode(s,target):
    validate(s,target)
    body=BODY.pack(b"FVS1",s["vfo_a_hz"],s["vfo_b_hz"],s["step_hz"],s["active"],0,
                   65535 if s["light_seconds"] is None else s["light_seconds"])
    return body+struct.pack("<I",zlib.crc32(body))

def decode(blob,target):
    if len(blob)!=SIZE or zlib.crc32(blob[:20])!=struct.unpack_from("<I",blob,20)[0]:
        raise ValueError("invalid snapshot size or CRC")
    magic,a,b,step,active,reserved,light=BODY.unpack_from(blob)
    if magic!=b"FVS1" or reserved:
        raise ValueError("unknown snapshot format")
    s=dict(vfo_a_hz=a,vfo_b_hz=b,step_hz=step,active=active,
           light_seconds=None if light==65535 else light)
    validate(s,target)
    return s
