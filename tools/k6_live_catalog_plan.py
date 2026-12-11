"""Offline, research-only catalog planning. Does not open a serial port.

Build a proposed KUL2 bank while retaining every existing object byte-for-byte.
Existing differing versions require explicit review rather than automatic
replacement. This is not an installable pack or authorization to write flash.
"""
from hashlib import sha256
from pathlib import Path

from k6_install import AUTO_SLOTS, auto_marker, sign, InstallError
from k6_pack_install import checked_file, PackError
from k6_user_store_migrate import objects, compact, upgrade, SECTOR
from k6_theme_package import unpack, pack
from k6_install import revision_theme_name
from modem import k6mod


def digest(data):
    return sha256(data).hexdigest()


def catalog_inputs(root, lock, *, expected_build=None):
    """Read only catalog artifacts. Never reuse the superseded firmware image."""
    root = Path(root)
    from k6_resident_catalog_research import VARIANT
    resident=lock.get('variant')==VARIANT
    data=resident and lock.get('packs')==['base','scan','designer','data']
    if lock.get('target') != 'fd6818b' or (not data and lock.get('packs') != ['base','scan','designer']):
        raise PackError('requires the exact three-pack or resident research four-pack catalog')
    if [m.get('name') for m in lock['modules']] != ['surf','explore_scan']+(['cardlink'] if data else []):
        raise PackError('unexpected research catalog module set')
    if resident:
        if (lock.get('research_only') is not True or lock.get('catalog_admitted') is not False or
            lock.get('physical_write_allowed') is not False or not expected_build or
            lock.get('firmware_build_id')!=expected_build or lock.get('module_api_max')!=34):
            raise PackError('resident catalog requires exact research build match')
    elif lock.get('variant') is not None:
        raise PackError('unknown catalog variant')
    levels={'surf':34 if resident else 16,'explore_scan':21,'cardlink':24}
    entries=[]
    for m in lock['modules']:
        if m['id'] != 'org.blowfang.k6.'+m['name'] or m['api_level']!=levels[m['name']]:
            raise PackError('invalid catalog identity or API')
        path=checked_file(root,m['path'],m['sha256'])
        import json
        manifest_path=path.parent/'manifest.json'
        manifest=json.loads(checked_file(root,str(manifest_path.relative_to(root.resolve())),m['manifest_sha256']).read_text())
        if (len(manifest.get('library',[]))!=1 or manifest['library'][0]['id']!=m['id'] or
            manifest['library'][0]['level']!=m['api_level'] or manifest['library'][0]['file']!=path.name or
            manifest.get('sha256',{}).get(path.name)!=m['sha256']):
            raise PackError('catalog manifest mismatch')
        if resident:
            expected_source='c/k6/mod/'+('surf_scan' if m['name']=='surf' else m['name'])+'.c'
            if m.get('source')!=expected_source or not m.get('source_sha256'):
                raise PackError('wrong resident catalog source')
        code=path.read_bytes()
        if digest(code)!=m['sha256']:
            raise PackError('catalog changed during verification')
        k6mod.bin_entry(code)
        entries.append(dict(id=m['id'],kind='module',level=m['api_level'],code=code))
    t=lock['theme_package']
    theme=checked_file(root,t['path'],t['sha256']).read_bytes()
    if digest(theme)!=t['sha256'] or len(theme)!=t['bytes']:
        raise PackError('theme changed during verification')
    unpack(theme,include_name=True)
    return entries,theme


def plan(raw, entries, theme, *, arena=11776, live_limit=7168, api_max=24, extended_ids=False):
    """Return a review-only compact image and report, never touching a device.

    A serial of 1 in new stored envelopes is an offline placeholder, not a
    replay-safe live upload serial. Firmware admission remains independent.
    """
    original=objects(upgrade(raw,preserve_opaque=True)[0])
    proposed=dict(original)
    available=range(255) if extended_ids else AUTO_SLOTS
    rows=[]
    ids=set()
    def free(order):
        try:return next(s for s in order if s not in proposed)
        except StopIteration:raise InstallError('no unoccupied catalog slot')
    for item in entries:
        identity=item['id']
        if identity in ids or item.get('kind')!='module' or not 1<=item['level']<=api_max:
            raise InstallError('duplicate or unsupported catalog entry')
        ids.add(identity)
        marker=auto_marker(identity)
        # Detect even a stale or differently authenticated matching identity;
        # never silently allocate a duplicate or overwrite an existing object.
        matches=[s for s,b in proposed.items() if len(b)>=48 and
                 b[:3]==b'K6M' and b[-32:-8]==marker]
        if len(matches)>1:raise InstallError('ambiguous catalog identity: '+identity)
        slot=matches[0] if matches else free(available)
        if slot not in available:raise InstallError('catalog identity in reserved slot')
        image=sign(dict(item,slot=slot,_auto=True),1,None)
        if len(image)>arena:raise InstallError('catalog envelope exceeds arena: '+identity)
        if matches:
            old=proposed[slot]
            if (len(old)!=len(image) or old[:8]!=image[:8] or old[12:-8]!=image[12:-8] or
                old[-8:]!=k6mod.image_tag(None,old[:-8])):
                raise InstallError('existing version requires explicit review: '+identity)
            operation='retain'
        else:
            proposed[slot]=image
            operation='add'
        rows.append(dict(id=identity,slot=slot,bytes=len(image),operation=operation,
                         live_eligible=len(image)<=live_limit,api_level=item['level'],sha256=digest(proposed[slot])))
    token,name=unpack(theme,include_name=True)
    themes={}
    for s,b in proposed.items():
        if s not in available or b[:3]!=b'K6T':continue
        try:_,label=unpack(b,include_name=True)
        except ValueError:continue
        themes[s]=(label,b)
    existing=next((s for s,(label,b) in themes.items() if b==theme or
                   (name and label==revision_theme_name(name,s) and b==pack(token,label))),None)
    if existing is None:
        slot=free(available if extended_ids else (*range(16,32),*range(9)))
        if name and any(label.casefold()==name.casefold() for label,_ in themes.values()):
            theme=pack(token,revision_theme_name(name,slot))
        proposed[slot]=theme
        operation='add'
    else:
        slot=existing;operation='retain'
    rows.append(dict(id='theme',slot=slot,bytes=len(proposed[slot]),operation=operation,
                     live_eligible=False,sha256=digest(proposed[slot])))
    bank,manifest=compact(proposed)
    final=objects(bank)
    if final!=proposed or any(final[s]!=b for s,b in original.items()):
        raise InstallError('catalog plan failed object preservation')
    return bank,dict(research_only=True,catalog_admitted=False,physical_write_allowed=False,
                     source_sha256=digest(raw),proposed_sha256=digest(bank),
                     preserved_objects=len(original),objects=len(final),
                     free_sectors=126-sum(k for _,_,k in manifest),catalog=rows)
