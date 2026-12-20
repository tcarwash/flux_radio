"""Build offline UV-21 stored module envelopes and KUL2 bank images.

Caller must supply the intended key and explicit object IDs. This module
never reads private key files, opens serial, or admits physical writes.
"""
import struct
from k6_user_store_migrate import compact, objects
from modem.k6mod import siphash24

MAX_IMAGE=12288-256
def named_code(code,entry,name):
    """Reuse K6NM prefix; 16-byte shift preserves PIC alignment/relative offsets."""
    if not isinstance(name,str) or not 1<=len(name)<=12 or not name.strip() or any(
            c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -/." for c in name):
        raise ValueError("invalid Flux module display name")
    if not 0<=entry<len(code) or entry%2 or code.startswith(b'K6NM'):
        raise ValueError("invalid or already named module code")
    return b'K6NM'+name.encode('ascii').ljust(12,b'\0')+code,entry+16

def envelope(code,entry,serial,key,id,level=1):
    if not 0<=id<255 or not 1<=level<=2:
        raise ValueError("invalid library object ID or UV-21 API level")
    if len(key)!=16 or not 1<=serial<=0xffffffff:
        raise ValueError("invalid key size or module serial")
    if not 0<=entry<len(code) or entry%2 or len(code)+24>MAX_IMAGE:
        raise ValueError("invalid code length or entry")
    body=struct.pack('<3sBHHIBBBB',b'U2M',1,len(code),entry,serial,level,1,0,id)+code
    return body+struct.pack('<Q',siphash24(key,body))

def build_bank(entries):
    """Exact shared KUL2 image, preserving unrelated typed/opaque objects."""
    bank,manifest=compact(entries)
    if objects(bank)!=entries:
        raise ValueError("KUL2 bank failed round trip")
    return bank,manifest
