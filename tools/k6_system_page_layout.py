"""Registered system-page placements for protected Scan research; no radio I/O."""
from pathlib import Path
import json
import struct
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modem import k6mod
MANIFEST=ROOT/'config/k6-system-page-layout.json'


def layout(include_draw=False,include_theme=False):
    d=json.loads(MANIFEST.read_text())
    if d['schema']!=1 or d['arena_bytes']!=11776 or d['catalog_admitted'] is not False:raise ValueError('unexpected research layout')
    if d['bank']!={'base':0x19c000,'end':0x200000,'directory_bytes':4096}:raise ValueError('unexpected bank')
    if d['staging']!={'base':0x1fc000,'end':0x200000,'executable':False,'max_envelope':8216}:raise ValueError('unexpected staging region')
    pages={p['id']:p for p in d['pages']}
    if len(pages)!=len(d['pages']) or set(pages)!={18,20,21}:raise ValueError('invalid page registry')
    for id,p in pages.items():
        if p['functions']!=(2 if id==18 else 1) or p['capacity']!=2048 or p['offset']!=(8044 if id==21 else 0) or p['lease']!=('retired-dma-ring' if id==21 else 'foreground'):raise ValueError('invalid page placement')
    optional=d['optional_pages']
    if optional!=[{'id':22,'name':'surf-wide-render','functions':1,'offset':7664,'capacity':3072,'lease':'wide-surf'},{'id':23,'name':'designer-theme-parser','functions':1,'offset':0,'capacity':4096,'lease':'theme-parse'}]:raise ValueError('invalid wide SURF lease')
    if include_draw:pages[22]=optional[0]
    if include_theme:
        if not include_draw:raise ValueError('theme page needs four-page profile')
        pages[23]=optional[1]
    return d,pages


def validate_pages(images,arena_base,identity,*,require_complete=True,include_draw=False,include_theme=False):
    """Validate exact build, executable bounds, placement and registered page set.

    CRC only (legacy cable-only format). Not a signing or installation action.
    """
    d,pages=layout(include_draw,include_theme);seen=set()
    if len(identity)!=8 or arena_base%4 or not 0x20000000<=arena_base<=0x20008000-d['arena_bytes']:raise ValueError('invalid build or arena')
    for image in images:
        image=bytes(image)
        if len(image)<46:raise ValueError('short envelope')
        magic,id,functions=struct.unpack_from('<HBB',image,16)
        if id not in pages or id in seen:raise ValueError('unregistered or duplicate page')
        p=pages[id];seen.add(id)
        if magic!=0x504b or functions!=p['functions'] or not 42+4*functions<=len(image)<=p['capacity']:raise ValueError('bad page table or size')
        if image[:4]!=b'K6S\x01' or image[6:8]!=b'\0\0' or image[12:16]!=b'\x01\x03\0\0' or int.from_bytes(image[4:6],'little')+24!=len(image):raise ValueError('bad envelope')
        if image[-16:-8]!=identity or image[-8:]!=k6mod.image_tag(None,image[:-8]):raise ValueError('wrong build or CRC')
        org=struct.unpack_from('<I',image,20)[0]
        if org!=arena_base+p['offset']+16:raise ValueError('wrong page address')
        for f in struct.unpack_from(f'<{functions}I',image,24):
            if not f&1 or not org+8+4*functions<=f-1<=org+len(image)-34:raise ValueError('entry outside page')
    if require_complete and seen!=set(pages):raise ValueError('incomplete system page set')
    return seen


def rust_registry(include_draw=False):
    _,pages=layout(include_draw)
    return '\n'.join(f'    {p["id"]} => Some(({p["offset"]},{p["capacity"]},{p["functions"]})), ' for p in pages.values()).rstrip()+ '\n'


def pack_research_bank(images,arena_base,identity,*,include_draw=False,include_theme=False):
    """Produce a complete offline research bank, not a provisioning command."""
    images=[bytes(x) for x in images]
    validate_pages(images,arena_base,identity,include_draw=include_draw,include_theme=include_theme)
    d,_=layout(include_draw,include_theme);base,end=d['bank']['base'],d['bank']['end']
    bank=bytearray(b'\xff'*(end-base));bank[:12]=b'KSD1'+identity
    pos=d['bank']['directory_bytes']
    for image in sorted(images,key=lambda x:x[18]):
        if pos+len(image)>d['staging']['base']-base:raise ValueError('bank full')
        struct.pack_into('<II',bank,16+8*image[18],base+pos,len(image))
        bank[pos:pos+len(image)]=image;pos=(pos+len(image)+3)&~3
    return bytes(bank)
