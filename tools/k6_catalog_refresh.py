"""Plan and refresh only positively identified, verified installed modules.

No format, bulk erase or name-based replacement. KUL2 puts are copy-on-write.
The preview fingerprint covers old and replacement bytes, build and allocation.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import subprocess
from pathlib import Path

from k6_install import (AUTO_SLOTS, InstallError, auto_marker, k6mod,
                        live_ready, sign)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def catalog_candidates(repos, root, experimental=False):
    """Load validated ordinary bundles; do not execute third-party build scripts."""
    by_marker = {}
    fixed = {}
    for repo in repos:
        if not repo.get('bundle') or repo.get('install_blocked'):
            continue
        if repo.get('status') not in ('tested', 'targeted') and not (
            experimental and repo.get('status') == 'experimental'):
            continue
        path = Path(repo['bundle']['path']).resolve()
        try:
            manifest = json.loads((path/'manifest.json').read_text())
            if manifest['format'] != 1:
                continue
            for entry in manifest['library']:
                if entry.get('kind') != 'module':
                    continue
                filename = entry['file']
                if Path(filename).name != filename:
                    continue
                code = (path/filename).read_bytes()
                if digest(code) != manifest['sha256'].get(filename):
                    continue
                item = dict(entry, code=code, caps=repo.get('required_caps', []),
                            title=repo.get('title', entry.get('name', filename)))
                # A curated local source may be newer than its checked-in bundle.
                # Only this project's explicitly mapped source is rebuilt, on demand.
                source = repo.get('source_module')
                local = Path(repo.get('path', path)).resolve().parent == (root/'local-modules').resolve()
                if local and source and manifest.get('flux_source_module') == source:
                    src = root/'c/k6/mod'/f'{source}.c'
                    if src.parent == root/'c/k6/mod' and src.is_file():
                        item['source'] = src
                        item['expected_api'] = repo.get('expected_api')
                slot = entry.get('slot')
                if slot is None:
                    marker = auto_marker(entry['id'])
                    by_marker.setdefault(marker, []).append(item)
                    # Guided feature pack and curated local catalog used two
                    # namespaces for this one built-in module.
                    if local and source == 'fluxtnc' and entry['id'] == 'org.ag7su.k6.fluxtnc':
                        alias = dict(item, id='org.blowfang.k6.fluxtnc')
                        by_marker.setdefault(auto_marker(alias['id']), []).append(alias)
                elif type(slot) is int and slot in AUTO_SLOTS:
                    fixed.setdefault(slot, []).append(item)
        except (OSError, ValueError, KeyError, TypeError, InstallError):
            continue
    return by_marker, fixed

def plan_refresh(link, repos, root, key_file='', experimental=False):
    caps, key, limit = live_ready(link, key_file, lambda *_: None)
    directory = link.library_directory()
    markers, fixed = catalog_candidates(repos, root, experimental)
    rows, plan = [], []
    seen = {}
    # Verify every ordinary envelope, including higher-API modules; never
    # infer identity from a displayed name or an unverified marker.
    for slot, (_, n) in sorted(directory.items()):
        if slot not in AUTO_SLOTS or not 25 <= n <= 16384:
            continue
        h = link.library_read(slot, 16)
        if (len(h) != 16 or h[:4] != b'K6M'+bytes([k6mod.ABI])
            or h[13] != 1 or h[15] != slot or not h[12]
            or int.from_bytes(h[4:6], 'little')+24 != n
            or int.from_bytes(h[6:8], 'little') >= n-24 or h[6]&1):
            continue
        old = link.library_read(slot, n)
        if old[:16] != h or len(old) != n or not hmac.compare_digest(old[-8:], k6mod.image_tag(key, old[:-8])):
            rows.append(dict(slot=slot, name=f'Slot {slot}', reason='Integrity check failed'))
            continue
        code = old[16:-8]
        marker = code[-24:] if code[-24:].startswith(b'K6AUTO1\0') else None
        if marker:
            seen.setdefault(marker, []).append(slot)
        plan.append((slot,old,code,marker))
    replacements = []
    for slot,old,code,marker in plan:
        name = k6mod.module_name(code) or f'Slot {slot}'
        row = dict(slot=slot,name=name,reason='')
        if marker:
            candidates = markers.get(marker, [])
            if len(seen[marker]) != 1:
                candidates = []
                row['reason'] = 'Duplicate installed identity'
        else:
            # A fixed-slot legacy module has no stable identity. Only an exact
            # binary match is sufficient to replace it, never a name match.
            candidates = [e for e in fixed.get(slot,[]) if e['code']==code]
        if len(candidates) != 1:
            row['reason'] = row['reason'] or ('Ambiguous catalog match' if candidates else 'No eligible catalog match')
        else:
            entry = dict(candidates[0], slot=slot, _auto=bool(marker))
            try:
                if any(not caps.get(cap) for cap in entry['caps']):
                    raise ValueError('Required firmware service unavailable')
                if entry.get('source'):
                    level = k6mod.source_level(str(entry['source']))
                    if level != entry['expected_api']:
                        raise ValueError('Source API differs from catalog policy')
                    entry['code'], offset = k6mod.build(str(entry['source']))
                    if offset != k6mod.bin_entry(entry['code']):
                        raise ValueError('Invalid module entry')
                    entry['level'] = level
                if not 1 <= entry.get('level',1) <= caps['module_api_max']:
                    raise ValueError('API not supported')
                if k6mod.module_name(entry['code']) != k6mod.module_name(code):
                    raise ValueError('Module name differs from installed identity')
                image = sign(entry, 1, key)
                if len(image) > limit:
                    raise ValueError(f'Exceeds live limit ({limit} B)')
                row['bytes'] = len(image)
                replacements.append((slot,old,entry,image))
            except (OSError, ValueError, RuntimeError, InstallError, subprocess.SubprocessError) as exc:
                row['reason'] = str(exc)
        rows.append(row)
    # Simulate the actual KUL2 first-fit allocator, retaining the old allocation
    # until the new directory publishes. Refuse to start an impossible batch.
    locations = dict(directory)
    accepted = []
    for slot,old,entry,image in replacements:
        occupied = set()
        for off,n in locations.values():
            start = off//4096-2
            occupied.update(range(start,start+(n+4095)//4096))
        k = (len(image)+4095)//4096
        start = next((i for i in range(127-k) if not occupied.intersection(range(i,i+k))), None)
        if start is None:
            next(r for r in rows if r['slot']==slot)['reason'] = 'No contiguous copy-on-write space'
            continue
        locations[slot] = ((start+2)*4096,len(image))
        accepted.append((slot,old,entry,image))
    fingerprint = digest(json.dumps([caps['build_id'], sorted(directory.items()),
        [(s,digest(old),digest(image)) for s,old,_,image in accepted]],sort_keys=True).encode())
    return rows, accepted, key, fingerprint

def apply_refresh(link, repos, root, key_file, experimental, expected, serials):
    rows, plan, key, fingerprint = plan_refresh(link,repos,root,key_file,experimental)
    if not expected or not hmac.compare_digest(expected,fingerprint):
        raise InstallError('Library or catalog changed. Preview cleanup again.')
    if not plan:
        raise InstallError('No eligible modules to refresh.')
    serials.advance_after(link.serial_watermark())
    if serials.n + len(plan) > 0xffffffff:
        raise InstallError('Module serial exhausted')
    completed = []
    for slot,old,entry,_ in plan:
        image = sign(entry,serials.next(),key)
        try:
            result = link.mutate_library(image)
            if not result.get('verified'):
                raise InstallError('Readback not verified')
        except (InstallError,OSError,ValueError) as exc:
            raise InstallError(f'Refreshed {len(completed)} module(s); stopped at slot {slot}: {exc}. Read the library again.') from exc
        completed.append(slot)
    return completed
