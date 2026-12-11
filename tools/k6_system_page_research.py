#!/usr/bin/env python3
"""Build exact protected-Scan three-page offline research bank, never install."""
import argparse
import hashlib
import json
from pathlib import Path
from k6_pages import build_id
from k6_scan_fft_page import arena_layout,placement,envelope
from k6_system_page_layout import layout,pack_research_bank
from k6_channel_page import build as channel
from k6_settings_page import build as settings


def build(elf,generated,output,*,include_draw=False,include_theme=False):
    identity=build_id(elf);base,arena=arena_layout(elf);ring=placement(base,arena)
    v9_only=(generated/".flux-theme-v9-only").is_file()
    if v9_only and not include_theme:raise ValueError("V9-only build requires theme page")
    output.mkdir(parents=True,exist_ok=False)
    a=output/'page18.k6s';b=output/'page20.k6s';c=output/'page21.k6s'
    channel(None,elf,a,identity=identity,settings_source=generated/'src/app/settings.rs')
    settings(None,elf,b,identity=identity)
    c.write_bytes(envelope(ring,identity))
    images=[p.read_bytes() for p in (a,b,c)]
    if include_draw:
        from k6_surf_draw_page import envelope as draw_page
        data=draw_page(base,identity);(output/'page22.k6s').write_bytes(data);images.append(data)
    if include_theme:
        from k6_theme_page_probe import build as theme_code
        from modem import k6mod
        data=k6mod.image(theme_code(base+16,v9_only=v9_only)+identity,0,1,None,level=1,lib=0,page=True,magic=b'K6S');(output/'page23.k6s').write_bytes(data);images.append(data)
    bank=pack_research_bank(images,base,identity,include_draw=include_draw,include_theme=include_theme)
    (output/'research-bank.bin').write_bytes(bank)
    receipt={'research_only':True,'catalog_admitted':False,'theme_v9_only':v9_only,'build_id':identity.hex(),'arena_base':base,'arena_bytes':arena,'bank_sha256':hashlib.sha256(bank).hexdigest(),'pages':[{'id':p[18],'bytes':len(p),'sha256':hashlib.sha256(p).hexdigest()} for p in images]}
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('elf',type=Path);p.add_argument('generated',type=Path);p.add_argument('output',type=Path);p.add_argument('--surf-draw',action='store_true');p.add_argument('--theme-page',action='store_true');a=p.parse_args();build(a.elf,a.generated,a.output,include_draw=a.surf_draw,include_theme=a.theme_page)
