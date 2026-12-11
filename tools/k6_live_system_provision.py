"""Explicit live-V2 provisioning for matched experimental system pages.

No port opener, MCU flash command or release admission. Caller owns the
exclusive radio session. A failed mutation is never retried automatically.
"""
import hashlib,json,struct
from pathlib import Path
from k6_system_page_layout import pack_research_bank
from k6_install import InstallError

BASE=0x19c000
IDS=(18,20,21,22,23)
def digest(b):return hashlib.sha256(b).hexdigest()

def load_pages(directory):
    d=Path(directory);r=json.loads((d/'receipt.json').read_text())
    identity=bytes.fromhex(r['build_id'])
    if (r.get('research_only') is not True or r.get('catalog_admitted') is not False
        or len(identity)!=8 or r['arena_bytes']!=11776
        or [p['id'] for p in r['pages']]!=list(IDS)):
        raise ValueError('unexpected experimental system receipt')
    pages=[]
    for row in r['pages']:
        p=(d/f"page{row['id']}.k6s").read_bytes()
        if len(p)!=row['bytes'] or digest(p)!=row['sha256']:
            raise ValueError('system page digest mismatch')
        pages.append(p)
    bank=(d/'research-bank.bin').read_bytes()
    if digest(bank)!=r['bank_sha256'] or bank!=pack_research_bank(pages,r['arena_base'],identity,include_draw=True,include_theme=True):
        raise ValueError('system bank reconstruction mismatch')
    return r,identity,pages,bank

def install(link,directory):
    r,identity,pages,bank=load_pages(directory)
    caps=link.module_capabilities()
    if (not link.wire_v2 or caps['build_id']!=identity.hex() or
        not caps['scanner'] or not caps['designer'] or not caps['cable_only']
        or link.info()['arena']!=r['arena_bytes']):
        raise InstallError('target does not match experimental system pages')
    st=link.status()
    if not st['standby_idle'] or st['transmitting']:
        raise InstallError('radio not idle')
    def result(cmd,arg=0,payload=b''):
        d=link.request_v2(cmd,arg,payload)
        if len(d)!=4:raise InstallError('malformed system acknowledgement')
        return struct.unpack('<i',d)[0]
    old=link.timeout
    try:
        link.timeout=max(old,3.)
        if result(0x88,0,identity)!=0:raise InstallError('system begin rejected')
        for page in pages:
            for offset in range(0,len(page),128):
                if link.request_v2(0x89,offset,page[offset:offset+128])!=b'':
                    raise InstallError('unexpected system chunk reply')
            if result(0x8a,len(page))!=len(page):
                raise InstallError('system page commit rejected')
        if result(0x8b)!=0:raise InstallError('system finish rejected')
    except (InstallError,OSError) as exc:
        raise InstallError('system provisioning interrupted or uncertain; inspect bank before restarting') from exc
    finally:link.timeout=old
    # Firmware lazily erases only used sectors. Check the entire active
    # directory and allocated sector prefix, not irrelevant stale tail bytes.
    end=max(struct.unpack_from('<II',bank,16+8*i)[0]+struct.unpack_from('<II',bank,16+8*i)[1] for i in IDS)
    span=((end-BASE+4095)//4096)*4096
    if link.read(BASE,span)!=bank[:span]:
        raise InstallError('system directory/payload readback mismatch')
    st=link.status()
    if st['transmitting'] or not st['standby_idle'] or link.module_capabilities()['build_id']!=identity.hex():
        raise InstallError('system installed but final status differs')
    return dict(build_id=identity.hex(),pages=list(IDS),verified_bytes=span,verified=True)
