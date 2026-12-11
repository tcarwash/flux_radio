"""Research-only in-place KUL2 upgrade review. No flash/serial opening.
A snapshot must be made on the actual radio before any eventual flash.
Never replace unidentified modules by label alone.
"""
from hashlib import sha256
from pathlib import Path
import json
from k6_install import AUTO_SLOTS, AUTO_ID_MAGIC, auto_marker, sign, InstallError, revision_theme_name
from k6_user_store_migrate import BASE, END, SECTOR, locations, objects
from k6_user_store_restore import persist
from k6_theme_package import unpack, pack
from modem import k6mod

def digest(b):return sha256(b).hexdigest()

def read_snapshot(link):
    raw=bytes(link.read(BASE,END-BASE))
    cal=bytes(link.read(0xf000,4096))
    if len(raw)!=END-BASE or len(cal)!=4096:
        raise ValueError("short backup read")
    locations(raw)
    return raw,cal

def reported_build(link):
    query=getattr(link,"module_capabilities",None) or link.capabilities
    return query().get("build_id")


def snapshot(link, directory, *, radio_id, source_build, target_build):
    """Capture the complete chip, repeat KUL2/calibration reads, persist privately."""
    directory=Path(directory)
    if not radio_id or not source_build or not target_build:
        raise ValueError("explicit radio and build identities required")
    if reported_build(link)!=source_build:
        raise ValueError("source build mismatch")
    full=bytes(link.read(0,0x200000))
    if len(full)!=0x200000:raise ValueError("short full SPI backup read")
    raw,cal=read_snapshot(link)
    if (full[BASE:END]!=raw or full[0xf000:0x10000]!=cal or
        reported_build(link)!=source_build):
        raise ValueError("unstable backup read")
    directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    persist(directory/'full-spi.bin',full)
    persist(directory/'user-bank.bin',raw)
    persist(directory/'calibration.bin',cal)
    record=dict(research_only=True,physical_write_allowed=False,radio_id=radio_id,
                source_build=source_build,target_build=target_build,
                bank_sha256=digest(raw),calibration_sha256=digest(cal),objects=len(objects(raw)),
                full_spi_sha256=digest(full),full_spi_bytes=len(full),
                radio_writes=False,kul2_second_pass_identical=True,calibration_second_pass_identical=True)
    persist(directory/'retention.json',json.dumps(record,indent=2).encode())
    return record

def verify_retention(link,directory,*,radio_id,target_build):
    """Check a fresh post-boot full bank AND calibration, not just the directory."""
    directory=Path(directory)
    r=json.loads((directory/'retention.json').read_text())
    if (r.get("research_only") is not True or r.get("physical_write_allowed") is not False or
        r.get("radio_id")!=radio_id or r.get("target_build")!=target_build or
        reported_build(link)!=target_build):
        raise ValueError("retention identity mismatch")
    raw=(directory/'user-bank.bin').read_bytes();cal=(directory/'calibration.bin').read_bytes()
    full=(directory/'full-spi.bin').read_bytes()
    if (len(raw)!=END-BASE or len(cal)!=4096 or digest(raw)!=r["bank_sha256"] or
        digest(cal)!=r["calibration_sha256"] or len(objects(raw))!=r["objects"] or
        len(full)!=0x200000 or digest(full)!=r["full_spi_sha256"] or
        full[BASE:END]!=raw or full[0xf000:0x10000]!=cal or
        r.get("radio_writes") is not False or r.get("kul2_second_pass_identical") is not True or
        r.get("calibration_second_pass_identical") is not True):
        raise ValueError("retention backup integrity mismatch")
    if read_snapshot(link)!=(raw,cal) or reported_build(link)!=target_build:
        raise ValueError("retained bytes differ; stop without writing")
    return r

def review(raw, entries, theme, *, replacements=None):
    """Model actual first-fit allocator. Replacement approval binds slot + old digest.
    No compact image is produced. New serials below are placeholders only.
    """
    replacements=dict(replacements or {})
    prior=objects(raw)
    current=dict(prior)
    layout=locations(raw)
    extents={s:((a//SECTOR)-2,(n+SECTOR-1)//SECTOR) for s,(a,n) in layout.items()}
    operations=[]
    ids=set();claimed=set()
    def allocate(slot,blob):
        used={i for start,k in extents.values() for i in range(start,start+k)}
        count=(len(blob)+SECTOR-1)//SECTOR
        start=next((i for i in range(127-count) if all(j not in used for j in range(i,i+count))),None)
        if start is None:raise InstallError("no contiguous copy-on-write extent")
        extents[slot]=(start,count)
        current[slot]=blob
    def ordinary(slot,blob):
        return (len(blob)>=26 and blob[:4]==b'K6M\x01' and blob[13]==1 and
                blob[15]==slot and blob[12]!=0 and int.from_bytes(blob[4:6],'little')+24==len(blob)
                and blob[-8:]==k6mod.image_tag(None,blob[:-8]))
    for e in entries:
        identity=e['id']
        if identity in ids or e.get('kind')!='module' or not 1<=e['level']<=34:
            raise InstallError("duplicate or unsupported module")
        ids.add(identity)
        marker=auto_marker(identity)
        matches=[s for s,b in current.items() if len(b)>=48 and b[:3]==b'K6M' and b[-32:-8]==marker]
        if len(matches)>1:raise InstallError("ambiguous catalog identity")
        approved=replacements.pop(identity,None)
        if approved is not None:
            slot=approved['slot']
            old=current.get(slot)
            if (slot not in AUTO_SLOTS or old is None or not ordinary(slot,old) or
                digest(old)!=approved['sha256'] or (matches and matches!=[slot])):
                raise InstallError("replacement approval does not match exact ordinary object")
            # Don't steal an object already carrying a different catalog identity.
            if old[-32:-8].startswith(AUTO_ID_MAGIC) and old[-32:-8]!=marker:
                raise InstallError("replacement belongs to another identity")
        elif matches:
            slot=matches[0]
            old=current[slot]
        else:
            # A matching display name is a reason to stop, never proof of ID.
            name=e['code'][:16]
            if name.startswith(b'K6NM') and any(
                    ordinary(s,b) and b[16:32]==name for s,b in current.items()):
                raise InstallError("unmarked matching label requires exact replacement approval")
            slot=next((s for s in AUTO_SLOTS if s not in current),None)
            if slot is None:raise InstallError("no free catalog slot")
            old=None
        if slot not in AUTO_SLOTS or slot in claimed:raise InstallError("reserved or already claimed module slot")
        claimed.add(slot)
        image=sign(dict(e,slot=slot,_auto=True),1,None)
        if len(image)>7168:raise InstallError("module exceeds live limit")
        same=old is not None and ordinary(slot,old) and len(old)==len(image) and old[:8]==image[:8] and old[12:-8]==image[12:-8]
        if same:
            op='retain'
        elif old is not None:
            if approved is None:raise InstallError("existing version requires exact replacement approval")
            op='replace';allocate(slot,image)
        else:
            op='add';allocate(slot,image)
        operations.append(dict(id=identity,slot=slot,operation=op,bytes=len(image),old_sha256=digest(old) if old is not None else None,
                               placeholder_sha256=digest(current[slot]),new_extent=extents[slot]))
    if replacements:raise InstallError("unused replacement approval")
    token,name=unpack(theme,include_name=True)
    labels={}
    for s,b in current.items():
        if s not in AUTO_SLOTS or b[:3]!=b'K6T':continue
        try:_,labels[s]=unpack(b,include_name=True)
        except ValueError:continue
    existing=next((s for s,label in labels.items() if current[s]==theme or
                   (name and label==revision_theme_name(name,s) and current[s]==pack(token,label))),None)
    if existing is None:
        if len(theme)>1024:raise InstallError("theme exceeds research live limit")
        existing=next((s for s in (*range(16,32),*range(9)) if s not in current),None)
        if existing is None:raise InstallError("no free theme slot")
        if name and any(label.casefold() in (name.casefold(),revision_theme_name(name,s).casefold()) for s,label in labels.items()):
            theme=pack(token,revision_theme_name(name,existing))
        if len(theme)>1024:raise InstallError("theme exceeds research live limit")
        allocate(existing,theme);op='add'
    else:op='retain'
    operations.append(dict(id='theme',slot=existing,operation=op,bytes=len(current[existing]),placeholder_sha256=digest(current[existing])))
    changed={o['slot'] for o in operations if o['operation']=='replace'}
    if any(current[s]!=b for s,b in prior.items() if s not in changed):
        raise InstallError("unapproved object changed")
    return dict(research_only=True,physical_write_allowed=False,source_sha256=digest(raw),
                original_objects=len(prior),unchanged_objects=len(prior)-len(changed),
                free_sectors=126-sum(k for _,k in extents.values()),operations=operations)
