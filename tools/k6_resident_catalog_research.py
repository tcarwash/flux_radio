#!/usr/bin/env python3
"""Stage API34 catalog for the exact five-page research ELF. No release pack or I/O."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from k6_pages import build_id
from k6_scan_fft_page import arena_layout
from k6_pack_build import build_catalog_modules, digest
from k6_feature_packs import DEFAULT, DEFAULT_THEME, resolve
from k6_theme_package import pack
from k6_system_page_layout import pack_research_bank

VARIANT='fd6818b-resident-scan-research-v1'

def build(elf, bank_dir, output, *, data=False):
    elf,bank_dir,output=map(Path,(elf,bank_dir,output))
    receipt=json.loads((bank_dir/'receipt.json').read_text())
    identity=build_id(elf)
    base,arena=arena_layout(elf)
    bank=(bank_dir/'research-bank.bin').read_bytes()
    if (receipt.get('research_only') is not True or receipt.get('catalog_admitted') is not False or
        receipt.get('build_id')!=identity.hex() or receipt.get('arena_base')!=base or
        receipt.get('arena_bytes')!=arena or receipt.get('bank_sha256')!=hashlib.sha256(bank).hexdigest() or
        [p['id'] for p in receipt['pages']]!=[18,20,21,22,23]):
        raise ValueError('requires matching five-page research receipt')
    pages=[]
    for p in receipt['pages']:
        image=(bank_dir/f"page{p['id']}.k6s").read_bytes()
        if len(image)!=p['bytes'] or hashlib.sha256(image).hexdigest()!=p['sha256']:
            raise ValueError('system page digest mismatch')
        pages.append(image)
    if pack_research_bank(pages,base,identity,include_draw=True,include_theme=True)!=bank:
        raise ValueError('bank does not match registered pages')
    symbols=subprocess.check_output(['llvm-nm',str(elf)],text=True)
    for symbol in ('k6_scan_surf_main','kmx_xs_step','mod_scan_surf','surf_draw_load'):
        if symbol not in symbols:raise ValueError('missing resident scanner symbol: '+symbol)
    if data:
        sized=subprocess.check_output(['llvm-nm','-S','--demangle',str(elf)],text=True)
        fsk=[line.split() for line in sized.splitlines() if line.endswith('::mod_fsk_configured')]
        if len(fsk)!=1 or int(fsk[0][1],16)<64:
            raise ValueError('Data catalog requires linked configurable FSK implementation')
    output.mkdir(parents=True,exist_ok=False)
    plan=resolve(json.loads(DEFAULT.read_text()),['base','scan','designer']+(['data'] if data else []))
    modules=build_catalog_modules(plan,output,max_module_api=34,resident_scan=True)
    for m in modules:
        if (output/m['path']).stat().st_size+48>7168:
            raise ValueError('catalog envelope exceeds live staging limit')
    theme=output/'theme.fluxtheme'
    theme.write_bytes(pack(DEFAULT_THEME,v9_only=receipt.get("theme_v9_only",False)))
    lock=dict(format=1,target='fd6818b',packs=plan['packs'],variant=VARIANT,
              research_only=True,catalog_admitted=False,physical_write_allowed=False,
              firmware_build_id=identity.hex(),firmware_elf_sha256=digest(elf),
              bank_sha256=receipt['bank_sha256'],theme_v9_only=receipt.get("theme_v9_only",False),module_api_max=34,
              modules=modules,theme_package=dict(path=theme.name,bytes=theme.stat().st_size,sha256=digest(theme)))
    # Deliberately not pack.lock.json; no firmware.bin and no install command.
    (output/'research-catalog.json').write_text(json.dumps(lock,indent=2)+'\n')
    return lock

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf');p.add_argument('bank');p.add_argument('output');p.add_argument('--data',action='store_true')
    a=p.parse_args();print(json.dumps(build(a.elf,a.bank,a.output,data=a.data),indent=2))
