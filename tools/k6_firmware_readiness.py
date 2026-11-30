#!/usr/bin/env python3
"""Fail-closed *offline* Flux FD6818B native-inbox release-candidate audit.

Verifies exact binary/ELF/linker ownership and reruns the real Cortex-M0
simulator scenarios. Never opens a radio, serial port, SDR or physical SPI
and never claims that simulator tests qualify a field firmware release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))

CASE_COMMANDS = {
    'keypad_inbox': ('k6_native_inbox_fullboard.py', ()),
    'host_packet_failure': ('k6_native_inbox_packet_failure_fullboard.py', ()),
    'api27_modules': ('k6_shared_api27_module_scenarios.py',
                      ('--scenarios','host,kiss,api27,afsk,serialstress,afskburst')),
    'virtual_cable': ('k6_shared_api27_cable_scenarios.py',
                      ('--install-virtual','--remove-virtual',
                       '--expect-designer','yes')),
}
HARDWARE_GATES = (
    'Confirm exact flashed image/build ID and recovery image on this FD6818B radio',
    'Boot/VFO/LCD/keypad, both VFOs, Designer/Scan/Data menus and persistence',
    'RX squelch and speaker audio, band locks and settings recovery',
    'Native inbox local keys, battery warning, unread marker and no unintended SPI writes',
    'Cable read and V5 capabilities; signed module load/run/remove/readback',
    'Power switch/USB disconnect and ambiguous-operation recovery',
    'Local PTT release, independent TIM14 TX watchdog and IRQ/stack margins on dummy load',
    'Stable device/serial ownership with Hamlib and foreground module sessions',
)
IMAGE_LIMIT = 122_880
MIN_FLASH = 512
MIN_RAM0 = 256
MIN_STACK_MARGIN = 512


def _require(cond, why):
    if not cond:
        raise ValueError(why)


def verify_case(name: str, result: dict) -> dict:
    _require(isinstance(result,dict) and result.get('passed') is True,
             f'{name}: simulator did not report a pass')
    if name=='keypad_inbox':
        _require(result.get('initial')==[1,1] and
                 result.get('ack')==[1,0] and
                 result.get('dismissed')==[0,0] and
                 result.get('no_spi_mutations') is True and
                 result.get('no_automatic_ack') is True and
                 result.get('calls',{}).get('local')==[[1,1],[1,4]],
                 'keypad: incomplete local ACK/dismiss/no-SPI proof')
        return {'passed':True,'ack_dismiss':True,'spi_unchanged':True}
    if name=='host_packet_failure':
        _require(result.get('first_failure')==[1,1] and
                 result.get('after_repeat')==[1,1] and
                 result.get('after_success')==[1,1] and
                 result.get('after_rejection')==[2,2] and
                 result.get('notice_text')=='MODEM UNAVAILABLE' and
                 result.get('no_spi_mutation') is True,
                 'packet failure: incorrect trusted-event or SPI behavior')
        return {'passed':True,'trusted_failure_dedup':True}
    if name=='api27_modules':
        cases=result.get('scenarios',[])
        required={'host','kiss','api27','afsk','serialstress','afskburst'}
        found={case.get('scenario') for case in cases if isinstance(case,dict)}
        _require(len(cases)==len(required) and found==required,
                 'modules: six real compiled scenarios required')
        margins=[]
        expected_returns={'host':42,'kiss':0,'api27':27,
                          'afsk':0,'serialstress':64,'afskburst':0}
        for case in cases:
            _require(case.get('cpu_fault') in (None,'') and
                     case.get('return_code')==expected_returns.get(case['scenario']) and
                     type(case.get('main_stack_margin_from_bss')) is int,
                     'modules: CPU fault, unexpected return or missing stack margin')
            margins.append(case['main_stack_margin_from_bss'])
        _require(min(margins)>=MIN_STACK_MARGIN,
                 'modules: virtual main-stack margin below 512 bytes')
        return {'passed':True,'scenarios':sorted(found),'minimum_main_stack_margin':min(margins)}
    if name=='virtual_cable':
        install=result.get('virtual_install',{})
        remove=result.get('virtual_remove',{})
        _require(result.get('designer_capability') is True and
                 isinstance(install,dict) and install.get('readback_match') is True and
                 isinstance(remove,dict) and remove.get('directory_absent') is True and
                 type(result.get('main_stack_margin_observed')) is int and
                 result['main_stack_margin_observed']>=MIN_STACK_MARGIN and
                 not result.get('cpu_fault'),
                 'cable: Designer, install/remove readback or stack margin check failed')
        return {'passed':True,'virtual_install_readback':True,
                'virtual_remove_directory_absent':True,
                'main_stack_margin':result['main_stack_margin_observed']}
    raise ValueError(f'Unknown release audit case: {name}')


def run_simulation(name: str, image: Path, elf: Path) -> dict:
    if name not in CASE_COMMANDS:
        raise ValueError('Unknown release audit case')
    script,args=CASE_COMMANDS[name]
    command=[sys.executable,str(ROOT/'tools'/script),str(image),str(elf),*args]
    try:
        outcome=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,
                               timeout=170,check=False,stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f'{name}: simulator timeout') from exc
    if outcome.returncode:
        raise ValueError(f'{name}: simulator failed (rc={outcome.returncode}): '
                         + outcome.stderr[-1000:])
    try:
        return json.loads(outcome.stdout)
    except ValueError as exc:
        raise ValueError(f'{name}: simulator output is not JSON') from exc


def audit(image: Path, elf: Path, expected_sha256: str, *,
          runner=run_simulation, gate_fn=None) -> dict:
    """One fresh, exact-image offline audit; no saved test logs accepted."""
    from k6_build_identity import image_build_id
    from k6_native_inbox_link_gate import gate as native_gate
    image=Path(image)
    elf=Path(elf)
    _require(bool(re.fullmatch(r'[0-9a-f]{64}',expected_sha256)),
             'Expected SHA-256 must be 64 lowercase hex digits')
    _require(image.is_file() and elf.is_file(), 'Missing image or linked ELF')
    raw=image.read_bytes()
    sha=hashlib.sha256(raw).hexdigest()
    _require(sha==expected_sha256,'Image checksum changed: refusing stale artifact')
    _require(0<len(raw)<=IMAGE_LIMIT,'Flash image size invalid')
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix='flux-rc-elf-') as directory:
        extracted=Path(directory)/'elf.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(extracted)],
                       check=True,stdout=subprocess.DEVNULL,timeout=20)
        _require(extracted.read_bytes()==raw,'ELF does not correspond byte-for-byte to image')
    link=(gate_fn or native_gate)(elf,image)
    layout=link.get('layout',{})
    _require(link.get('allowed') is True and link.get('native_inbox') is True and
             link.get('mailbox_owner_count')==1 and
             link.get('resident_bytes')==976 and
             link.get('api27_callbacks')==6 and
             link.get('flash_bytes')==len(raw) and
             link.get('flash_free')==IMAGE_LIMIT-len(raw) and
             link['flash_free']>=MIN_FLASH and
             layout.get('arena_bytes') in (11776,12800) and
             type(layout.get('ram0_free')) is int and
             layout['ram0_free']>=MIN_RAM0 and
             type(layout.get('stack_reservation')) is int and
             layout['stack_reservation']>=4096,
             'Native inbox linker/flash/RAM0/stack ownership gate failed')
    result={}
    for name in CASE_COMMANDS:
        # Run the actual linked M0 image, not cached JSON evidence.
        result[name]=verify_case(name,runner(name,image,elf))
    return {
        'format':'flux-fd6818b-native-inbox-rc-audit-v1',
        'image_sha256':sha,
        'image_bytes':len(raw),
        'build_id':image_build_id(raw),
        'mode':'opt-in FD6818B native inbox + Designer; not a field release',
        'flash_free_bytes':link['flash_free'],
        'ram0_free_bytes':layout['ram0_free'],
        'module_arena_bytes':layout['arena_bytes'],
        'reserved_main_stack_bytes':layout['stack_reservation'],
        'linked_api27_callbacks':link['api27_callbacks'],
        'shared_resident_bytes':link['resident_bytes'],
        'emulator_checks':result,
        'simulator_qualified':True,
        'hardware_qualified':False,
        'release_ready':False,
        'physical_verification_required':list(HARDWARE_GATES),
        'not_proven_by_this_audit':[
            'signed modules or key identity','real physical ISR timing',
            'RF emissions and PTT watchdog behavior','actual flash/SPI endurance',
            'LED arbitration','private Catalog inbox access or persistence',
            'Sotto/codec API28-31'],
    }


def cli(argv=None) -> int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--image',type=Path,required=True)
    ap.add_argument('--elf',type=Path,required=True)
    ap.add_argument('--expected-sha256',required=True)
    ap.add_argument('--out',type=Path,
                    help='explicit destination for JSON evidence; never a firmware image')
    a=ap.parse_args(argv)
    try:
        result=audit(a.image,a.elf,a.expected_sha256)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        print(json.dumps({'simulator_qualified':False,'release_ready':False,
                          'error':str(exc)},indent=2))
        return 2
    if a.out:
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(cli())
