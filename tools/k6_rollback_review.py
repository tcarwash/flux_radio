"""Read-only review of exact archived K6 rollback data; no serial or flash entrypoint."""
import json,struct
from pathlib import Path
from k6_retained_upgrade import digest
from k6_build_identity import image_build_id
from k6_user_store_migrate import BASE,END,locations,objects
from modem import k6mod

SYS=0x19c000
CHIP=0x200000

def review(backup,rollback,rollback_receipt):
    backup,rollback,rollback_receipt=map(Path,(backup,rollback,rollback_receipt))
    r=json.loads((backup/'retention.json').read_text())
    full=(backup/'full-spi.bin').read_bytes()
    raw=(backup/'user-bank.bin').read_bytes();cal=(backup/'calibration.bin').read_bytes()
    if (r.get('research_only') is not True or r.get('physical_write_allowed') is not False or
        r.get('radio_writes') is not False or r.get('radio_id')!='e6af84bd' or
        not r.get('kul2_second_pass_identical') or not r.get('calibration_second_pass_identical') or
        len(full)!=CHIP or len(raw)!=END-BASE or len(cal)!=4096 or
        digest(full)!=r['full_spi_sha256'] or digest(raw)!=r['bank_sha256'] or
        digest(cal)!=r['calibration_sha256'] or full[BASE:END]!=raw or full[0xf000:0x10000]!=cal):
        raise ValueError('backup identity or repeated-read evidence mismatch')
    entries=objects(raw)
    if len(entries)!=r['objects']:raise ValueError('backup object count mismatch')
    # Legacy restore publishes both directory copies. Validate each separately.
    for copy in (0,1):
        test=bytearray(raw)
        off=(1-copy)*4096;test[off:off+4]=b'\xff'*4
        locations(test)
    previous=rollback.read_bytes();p=json.loads(rollback_receipt.read_text())
    if (p.get('firmware_rollback_candidate_only') is not True or
        p.get('radio_mcu_bytes_directly_read') is not False or
        p.get('radio_reported_build_id_match') is not True or
        p.get('image_build_id')!=r['source_build'] or image_build_id(previous)!=r['source_build'] or
        len(previous)!=p['image_bytes'] or digest(previous)!=p['source_checksum']):
        raise ValueError('rollback image provenance mismatch')
    if len(previous)>122880:raise ValueError('rollback image exceeds physical flash')
    system=full[SYS:]
    if system[:4]!=b'KSD1':raise ValueError('expected archived KSD1 directory')
    identity=system[4:12];pages=[];intervals=[]
    for id in range(256):
        a,n=struct.unpack_from('<II',system,16+8*id)
        if (a,n)==(0xffffffff,0xffffffff):continue
        if not id or a%4 or not SYS+4096<=a<CHIP or not 46<=n<=8192 or a+n>CHIP:
            raise ValueError('invalid archived system extent')
        if any(a<hi and a+n>lo for lo,hi in intervals):raise ValueError('overlapping system pages')
        intervals.append((a,a+n))
        page=full[a:a+n]
        if (page[:4]!=b'K6S\x01' or page[18]!=id or
            int.from_bytes(page[4:6],'little')+24!=n or page[-16:-8]!=identity or
            page[-8:]!=k6mod.image_tag(None,page[:-8])):
            raise ValueError('archived system page identity or integrity mismatch')
        pages.append(dict(id=id,address=a,bytes=n,sha256=digest(page)))
    return dict(research_only=True,physical_write_allowed=False,source_build=r['source_build'],
                rollback_sha256=digest(previous),rollback_bytes=len(previous),
                original_bank_sha256=digest(raw),objects=len(entries),
                original_system_sha256=digest(system),original_system_build=identity.hex(),
                original_system_matches_rollback=identity.hex()==r['source_build'],
                system_pages=pages,exact_system_restore_supported=False,
                mcu_direct_readback=False)
