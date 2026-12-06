#!/usr/bin/env python3
"""Read-only linked-ELF memory inventory for the 14976B K6 Sotto host.

A 1152B framebuffer is ALSO the external ARM module stack. Do not count
removing it as a valid stack recovery until a separate stack is proven.
This tool never connects to the radio, flashes firmware or keys PTT.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.k6_ram0_audit import audit

SRAM_MAIN_BASE=0x20001028
SRAM_TOP=0x20005ff0
RAM0_FLOOR_FREE=256
MAIN_STACK_FLOOR=4096
SOTTO_ARENA_MIN=14976
WATCH=('APP_SLOT','RX_RING','MOD_SCREEN','MIC_RESULT_BASE64',
       'MODULE_PAGE_BUFFER_STORAGE','K6MB_BUS','MENU','arena5ARENA')


def parse_symbols(text:str)->dict:
    symbols={}
    for row in text.splitlines():
        parts=row.split()
        if len(parts)!=4:continue
        try:a,size=int(parts[0],16),int(parts[1],16)
        except ValueError:continue
        name=parts[3]
        for suffix in WATCH:
            if name.endswith(suffix):
                if suffix in symbols:raise ValueError(f'Duplicate {suffix}: {symbols[suffix]}')
                symbols[suffix]={'address':f'0x{a:08x}','bytes':size,'symbol':name}
    for required in WATCH:
        if required not in symbols:raise ValueError(f'No linked {required}; wrong build or incomplete map')
    return symbols


def analyze(layout:dict,symbols:dict,*,voice_lab:bool=False,catalog_lab:bool=False)->dict:
    if catalog_lab and not voice_lab:raise ValueError('Catalog lab requires full voice_lab ABI and mailbox')
    arena=layout['arena_bytes'];stack=layout['stack_reservation'];free=layout['ram0_free']
    in_main=SRAM_TOP-SRAM_MAIN_BASE-arena-stack
    if in_main<0:raise ValueError('Impossible memory layout')
    required_reclaim=max(0,MAIN_STACK_FLOOR-stack)
    ram0_reclaim=max(0,RAM0_FLOOR_FREE-free)
    main_names=('MODULE_PAGE_BUFFER_STORAGE',) if catalog_lab else ('MODULE_PAGE_BUFFER_STORAGE','MENU')
    bus_in_ram0=int(symbols['K6MB_BUS']['address'],16)<SRAM_MAIN_BASE
    if any(int(symbols[k]['address'],16)<SRAM_MAIN_BASE for k in main_names):
        raise ValueError('LCD/module stack or Catalog cache unexpectedly relocated')
    if catalog_lab:
        if not(int(symbols['MENU']['address'],16)<SRAM_MAIN_BASE and symbols['MENU']['bytes']==419):
            raise ValueError('Catalog lab must preserve full 419-byte cached menu in RAM0')
        if symbols['APP_SLOT']['bytes']>1600:
            raise ValueError('Catalog lab retained disabled App UI state')
    if bus_in_ram0!=voice_lab:
        raise ValueError('Mailbox RAM0 location does not match explicit voice_lab mode')
    if voice_lab:
        if symbols['K6MB_BUS']['bytes']!=708:
            raise ValueError('Voice lab must preserve the 708-byte packet mailbox ABI')
        if symbols['APP_SLOT']['bytes']>2100:
            raise ValueError('Voice lab still carries inactive satellite/spectrum buffers')
        result_in_ram0=int(symbols['MIC_RESULT_BASE64']['address'],16)<SRAM_MAIN_BASE
        if result_in_ram0 != catalog_lab or symbols['MIC_RESULT_BASE64']['bytes']!=44:
            raise ValueError('Voice lab 44-byte serial result RAM0 placement disagrees with Catalog profile')
    major_names=main_names if voice_lab else (*main_names,'K6MB_BUS')
    return {
      'arena_bytes':arena,
      'main_ram_total_bytes':SRAM_TOP-SRAM_MAIN_BASE,
      'other_main_ram_statics_bytes':in_main,
      'protected_ram0_free_bytes':free,
      'main_stack_reservation_bytes':stack,
      'main_stack_floor_bytes':MAIN_STACK_FLOOR,
      'protected_ram0_floor_bytes':RAM0_FLOOR_FREE,
      'stack_shortfall_bytes':required_reclaim,
      'ram0_shortfall_bytes':ram0_reclaim,
      'major_main_static_bytes':{name:symbols[name]['bytes'] for name in major_names},
      'packet_mailbox_ram0':bus_in_ram0,
      'voice_lab':voice_lab,
      'catalog_lab':catalog_lab,
      'module_stack_also_used_for_display':True,
      'module_page_buffer_can_be_freed_without_replacement':False,
      'packet_mailbox_abi_must_not_be_silently_disabled':True,
      'catalog_caches_spi_names_for_module_execution':True,
      'status':'BLOCKED' if arena<SOTTO_ARENA_MIN or required_reclaim or ram0_reclaim else 'LAYOUT_MARGIN_PASS_ONLY',
      'radio_flash_authorized':False,
      'actual_runtime_stack_qualified':False,
    }


def app_fields(elf:Path,bytes_expected:int):
    try:from elftools.elf.elffile import ELFFile
    except ImportError:return {'available':False,'reason':'Optional pyelftools not installed; ELF symbol map still authoritative'}
    with elf.open('rb') as fp:
        dwarf=ELFFile(fp).get_dwarf_info()
        for cu in dwarf.iter_CUs():
            for die in cu.iter_DIEs():
                if die.tag!='DW_TAG_structure_type':continue
                name=die.attributes.get('DW_AT_name');size=die.attributes.get('DW_AT_byte_size')
                if not(name and name.value==b'App' and size and size.value==bytes_expected):continue
                items=[]
                for child in die.iter_children():
                    if child.tag!='DW_TAG_member':continue
                    name=child.attributes.get('DW_AT_name');offset=child.attributes.get('DW_AT_data_member_location')
                    if name and offset:
                        items.append((offset.value,name.value.decode(errors='replace')))
                items.sort()
                fields=[{'name':name,'offset':start,
                         'span_to_next_field_bytes':(items[i+1][0] if i+1<len(items) else bytes_expected)-start}
                        for i,(start,name) in enumerate(items)]
                return {'available':True,'app_bytes':bytes_expected,'fields':fields}
    return {'available':False,'reason':'No matching App DWARF structure in ELF'}


def report(elf:Path,*,voice_lab=False,catalog_lab=False)->dict:
    text=subprocess.check_output(['llvm-nm','-S',str(elf)],text=True)
    sym=parse_symbols(text)
    layout=audit(str(elf),mode='1')
    result=analyze(layout,sym,voice_lab=voice_lab,catalog_lab=catalog_lab)
    result.update({'image_elf':str(elf),'symbols':sym,'app_layout':app_fields(elf,sym['APP_SLOT']['bytes']),
                   'disclaimer':'Static linked layout only; not proof that module-stack, display, mailbox and callback lifetimes can overlap.'})
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--elf',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--voice-lab',action='store_true',help='Expect ABI-identical 708B mailbox in protected RAM0')
    ap.add_argument('--catalog-lab',action='store_true',help='Require full cached Catalog in RAM0, reduced unreachable UI state, and same API')
    a=ap.parse_args()
    if a.output.exists():ap.error('Refusing to overwrite static memory evidence')
    obj=report(a.elf,voice_lab=a.voice_lab,catalog_lab=a.catalog_lab)
    with a.output.open('x') as fp:json.dump(obj,fp,indent=2,sort_keys=True)
    print(json.dumps({k:obj[k] for k in ('status','arena_bytes','main_ram_total_bytes','other_main_ram_statics_bytes','stack_shortfall_bytes','ram0_shortfall_bytes','major_main_static_bytes','app_layout') if k!='app_layout'},indent=2))
    print('APP_FIELDS_DWARF',obj['app_layout'].get('available'),obj['app_layout'].get('app_bytes'))
    print('IMMUTABLE_RESULT',a.output)
if __name__=='__main__':main()
