"""Read-only offline decoder for the opt-in FIN1 / KUL2 inbox object payload.

Does NOT read a physical radio, allocate a KUL2 logical object ID, mutate SPI,
acknowledge messages or perform modem/serial/network actions. The caller must
explicitly opt in before private received text/callsign data is returned.
"""
from __future__ import annotations

from dataclasses import dataclass
import argparse
from pathlib import Path
import re
import struct
import zlib

MAGIC=b'FIN1'
VERSION=1
HEADER=12
ENTRY=40
MAX_ENTRIES=3
MAX_SIZE=HEADER+ENTRY*MAX_ENTRIES+4
CALL=re.compile(rb'^(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{3,8}$')


@dataclass(frozen=True)
class InboxItem:
    source_id: int
    nonce: int
    unread: bool
    callsign: str
    text: str


@dataclass(frozen=True)
class InboxSnapshot:
    generation: int
    items: tuple[InboxItem,...]


def decode(data:bytes, *, consent:bool=False)->InboxSnapshot:
    if consent is not True:
        raise PermissionError('Explicit consent required to decode plaintext inbox content')
    if not isinstance(data,bytes) or not 16<=len(data)<=MAX_SIZE:
        raise ValueError('Bad FIN1 snapshot length')
    if data[:4]!=MAGIC or data[4]!=VERSION or data[5]>MAX_ENTRIES or data[6:8]!=b'\x00\x00':
        raise ValueError('Unknown FIN1 version/header')
    count=data[5]
    if len(data)!=HEADER+ENTRY*count+4:
        raise ValueError('FIN1 count/size mismatch')
    if struct.unpack_from('<I',data,len(data)-4)[0]!=zlib.crc32(data[:-4]):
        raise ValueError('FIN1 CRC mismatch')
    generation=struct.unpack_from('<I',data,8)[0]
    result=[]
    seen=set()
    unread_by_source={}
    for i in range(count):
        off=HEADER+i*ENTRY
        source=struct.unpack_from('<H',data,off)[0]
        nonce=struct.unpack_from('<I',data,off+2)[0]
        unread,length=data[off+6:off+8]
        station=data[off+8:off+16]
        raw=data[off+16:off+40]
        if (source==0 or nonce==0 or unread>1 or not 1<=length<=24 or
            any(c<32 or c>126 for c in raw[:length]) or
            any(raw[length:])):
            raise ValueError('Invalid FIN1 inbox entry')
        prefix,sep,pad=station.partition(b'\0')
        if (sep and any(pad)) or (prefix and not CALL.fullmatch(prefix)):
            raise ValueError('Invalid FIN1 callsign')
        if (source,nonce) in seen:
            raise ValueError('Duplicate FIN1 source/nonce')
        seen.add((source,nonce))
        unread_by_source[source]=unread_by_source.get(source,0)+unread
        if unread_by_source[source]>2:
            raise ValueError('FIN1 per-source quota exceeded')
        result.append(InboxItem(source,nonce,bool(unread),prefix.decode('ascii'),
                                raw[:length].decode('ascii')))
    return InboxSnapshot(generation,tuple(result))


def main()->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot',type=Path,help='Standalone FIN1 object payload extracted offline')
    parser.add_argument('--show-private-inbox',action='store_true',
                        help='Explicitly permit showing stored plaintext callsigns and messages')
    args=parser.parse_args()
    if not args.show_private_inbox:
        parser.error('Explicit --show-private-inbox is required; this is plaintext user data')
    try:
        snapshot=decode(args.snapshot.read_bytes(),consent=True)
    except (ValueError,PermissionError,OSError) as exc:
        parser.error(str(exc))
    print(f'FIN1 generation={snapshot.generation}, messages={len(snapshot.items)}; read only')
    for item in snapshot.items:
        print(f'{"UNREAD" if item.unread else "READ"} source={item.source_id} '
              f'from={item.callsign or "(unknown)"}: {item.text}')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
