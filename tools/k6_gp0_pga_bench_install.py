#!/usr/bin/env python3
"""Install only the 446MHz GP0 RAW AIR baseline module on experimental K6.

Uses safe open DTR/RTS and the stock Flux rebooting cable library protocol;
writes a single KUL2 object into verified-free slot 25. No PTT or TX.
Requires fresh unchanged SPI backup, exact experimental host build, API30.
"""
import fcntl
import hashlib
import json
from pathlib import Path
import serial
import sys
import time

sys.path.insert(0,'/storage5/dev/flux-gp0-pga-20261205/tools')
from k6_live import LiveLink
from k6_port_lock import serial_lock
from k6_install import Cable,CpsLink,CABLE_HANDSHAKE,Serials,load,load_bundle,InstallError,LIB_BASE
from types import MethodType
from k6_user_store_migrate import BASE,END,locations
from modem import k6mod

P='/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04'
BENCH=Path('/home/tyler/flux-bench/sotto-aioc-20261205')
BACKUP=BENCH/'backup-before-pga/spi-current-20261205.bin'
BUNDLE=BENCH/'gp0-pga-candidates-vfo446-20261205/bundle-baseline-pga0'
REPORT=BENCH/'backup-before-pga/gp0-raw-baseline-install-report.json'
EXPECTED_BUILD='e966028bfd0b617e'
EXPECTED_SPI='e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f'
EXPECTED_CODE='d1afd7b1c336faa52d5b545a2c65234ff61e508b1bc27d07bb8142213c641357'

def install_baseline():
    backup=BACKUP.read_bytes()
    assert hashlib.sha256(backup).hexdigest()==EXPECTED_SPI and len(backup)==2097152
    directory=locations(backup[BASE:END])
    assert len(directory)==27 and 25 not in directory
    bundle=load_bundle(str(BUNDLE))
    e=bundle['library'][0]
    assert len(bundle['library'])==1 and e['level']==30 and e['resources']['ram_scratch_bytes']==4806
    module=BENCH/'gp0-pga-candidates-vfo446-20261205/gp0-pga-0-vfo446.bin'
    assert hashlib.sha256(module.read_bytes()).hexdigest()==EXPECTED_CODE
    assert k6mod.module_name(module.read_bytes())=='GP0 RAW AIR'
    assert BUNDLE.joinpath('module.bin').is_file()
    assert bundle['library'][0]['id']=='org.ag7su.flux.gp0-raw-air-pga-bench'
    assert bundle['library'][0].get('slot') is None
    assert not REPORT.exists()

    bench_lock=Path.home()/'.cache/flux/bench.lock'
    with bench_lock.open('a+b') as global_lock:
     fcntl.flock(global_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
     with serial_lock(P,operation='install GP0 RAW AIR API30 baseline only at empty KUL2 slot25'):
      s=serial.Serial(port=None,baudrate=115200,timeout=.05,write_timeout=.4,exclusive=True)
      s.dtr=False;s.rts=True;s.port=P
      try:
       s.open();s.dtr=False;s.rts=True
       link=LiveLink(s,timeout=2)
       info=link.info();st=link.status();caps=link.module_capabilities()
       if (not info['build_id'] or info['build_id'].hex()!=EXPECTED_BUILD
           or info['arena']!=12800 or caps['module_api_max']!=30
           or not caps['cable_only'] or
           st['transmitting'] or not st['standby_idle'] or
           st['battery_volts']<7.8 or
           any(v['hz']!=446000000 for v in st['vfos'])):
        raise RuntimeError('K6 experimental host incompatible or not idle')
       assert link.read(0xf000,4096)==backup[0xf000:0x10000]
       assert link.read(BASE,8192)==backup[BASE:BASE+8192]
       assert link.library_directory()==directory
       print('MODULE_INSTALL_PREFLIGHT_PASS',json.dumps({'build':EXPECTED_BUILD,'arena':12800,
             'api':caps['module_api_max'],'objects_before':len(directory)}),flush=True)
       cable=Cable(s,lambda *x,**k:print('CABLE',*x,flush=True),timeout=3)
       # The AIOC CDC ring cannot reliably tolerate the optimized cable
       # 500k/stream or an eight-frame read pipeline. Force verified 115200
       # one-request-at-a-time 64-byte reads for library preflights/readback.
       cable.read=MethodType(lambda self,addr,n,window=8,progress=None:
                             CpsLink.read(self,addr,n,window=1,progress=progress),cable)
       if not cable.handshake(CABLE_HANDSHAKE,wait=4.5,gap=.35):
        raise RuntimeError('No standard cable mode: no SPI write')
       cable_cap=cable.capabilities()
       if cable_cap['module_api_max']!=30 or not cable_cap['cable_only']:
        raise RuntimeError('Wrong cable module capability')
       if cable.library_directory()!=directory or cable.library_read(25,64)!=bytes([255])*64:
        raise RuntimeError('Expected exactly fresh KUL2 library and free slot25')
       print('EXACT_SLOT25_FREE_AND_CABLE_MODE_VALID',flush=True)
       # All module writes are delegated to official guarded loader; the
       # automatic identity marker prevents clobbering unrelated objects.
       # Use a preverified fixed free slot instead of scanning and decoding
       # every unrelated module in the old packed directory.
       bundle['library'][0]['slot']=25
       load(cable,bundle,None,Serials(),log=lambda *x,**k:print('LOAD',*x,flush=True),
            only={25},verify=True,skip_key_check=True)
       new=cable.library_directory()
       if len(new)!=28 or 25 not in new:
        raise RuntimeError('Wrong KUL2 slot selected or other objects missing')
       if {slot:ext for slot,ext in new.items() if slot!=25}!=directory:
        raise RuntimeError('Unrelated packed library extents changed')
       stored=cable.library_read(25,new[25][1])
       if (stored[:4]!=b'K6M\x01' or stored[12]!=30 or stored[15]!=25 or
           k6mod.module_name(stored[16:-8])!='GP0 RAW AIR'):
        raise RuntimeError('Installed module did not read back as expected')
       print('MODULE_SLOT25_READBACK_OK',len(stored),hashlib.sha256(stored).hexdigest(),flush=True)
       cable.end()
       time.sleep(1.3)
       link=LiveLink(s,timeout=2)
       for trial in range(8):
        try:
         st2=link.status();i2=link.info();break
        except InstallError:
         if trial==7:raise
         time.sleep(.4)
       if not i2['build_id'] or i2['build_id'].hex()!=EXPECTED_BUILD:
        raise RuntimeError('Module install returned to unexpected MCU image')
       if st2['transmitting'] or not st2['standby_idle']:
        raise RuntimeError('Module install unexpectedly keyed the radio')
       if link.read(0xf000,4096)!=backup[0xf000:0x10000]:
        raise RuntimeError('Post-install calibration changed')
       after=link.library_directory()
       if after!=new:raise RuntimeError('Post-reset directory mismatch')
       record={'status':'PASS','radio_build':EXPECTED_BUILD,'installed_slot':25,
               'module_name':'GP0 RAW AIR','api_level':30,
               'module_envelope_sha256':hashlib.sha256(stored).hexdigest(),
               'new_library_objects':28,'other_objects_unchanged':True,
               'radio_is_idle':True,'calibration_unchanged':True,'tx_sent':False,
               'module_execution_tested':False}
       REPORT.write_text(json.dumps(record,indent=2)+'\n')
       print('MODULE_INSTALL_COMPLETE',json.dumps(record),flush=True)
      finally:
       if s.is_open:s.dtr=False;s.rts=True;s.close()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--experimental-firmware-confirmed',action='store_true')
    args=parser.parse_args()
    if not (args.execute and args.experimental_firmware_confirmed):
        parser.error('Installation requires --execute --experimental-firmware-confirmed')
    install_baseline()
