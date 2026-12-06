#!/usr/bin/env python3
"""Install only bounded PGA12 mailbox probe in previously qualified K6 slot25.

Attended research only. The AIOC USB CDC must send serialized (window=1)
CPS read requests at 115200bps. No PTT, module launch, TX, or firmware flash.
Fail closed if prior envelope digest, 27 baseline catalog objects, API and
factory calibration cannot all be verified. Does not delete other slots.
"""
from __future__ import annotations
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import serial
import sys
import time
from types import MethodType
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_live import LiveLink
from k6_port_lock import serial_lock
from k6_install import Cable,CpsLink,CABLE_HANDSHAKE,Serials,load,load_bundle,InstallError
from k6_user_store_migrate import BASE,END,locations
from modem import k6mod

PORT='/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04'
BENCH=Path('/home/tyler/flux-bench/sotto-aioc-20261205')
PRIVATE=BENCH/'backup-before-pga'
SNAPSHOT=PRIVATE/'spi-current-20261205.bin'
MANIFEST=BENCH/'gp0-pga-mailbox-vfo446-20261205/manifest.json'
BUNDLE_BASE=BENCH/'gp0-pga-mailbox-vfo446-20261205'
BUILD='e966028bfd0b617e'
SPI_SHA='e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f'
BASELINE_REPORT=PRIVATE/'gp0-raw-baseline-install-report.json'
SLOT=25
CODES=(12,)


def require(flag,why):
    if not flag:raise RuntimeError(why)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--new-code',type=int,required=True,choices=CODES)
    ap.add_argument('--old-report',type=Path,required=True)
    ap.add_argument('--report',type=Path,required=True)
    ap.add_argument('--execute',action='store_true')
    a=ap.parse_args()
    require(a.execute,'Radio slot replacement requires explicit --execute')
    require(not a.report.exists(),'Replacement report exists; refuse duplicate operation')
    require(a.old_report.exists(),'Missing verified prior slot25 install report')
    old_report=json.loads(a.old_report.read_text())
    require(old_report.get('status')=='PASS' and old_report.get('radio_build')==BUILD
            and old_report.get('installed_slot')==25
            and old_report.get('api_level')==30,
            'Prior physical install report incompatible')
    old_sha=old_report.get('module_envelope_sha256')
    require(isinstance(old_sha,str) and len(old_sha)==64,'Missing old on-radio envelope digest')
    snap=SNAPSHOT.read_bytes()
    require(len(snap)==2097152 and hashlib.sha256(snap).hexdigest()==SPI_SHA,
            'Original complete SPI snapshot changed')
    original=locations(snap[BASE:END])
    require(len(original)==27 and 25 not in original,'Baseline KUL2 snapshot changed')
    candidates=json.loads(MANIFEST.read_text())['modules']
    selected=[r for r in candidates if r['pga_code']==a.new_code]
    require(len(selected)==1,'Unexpected candidate module')
    candidate=selected[0]
    source=BUNDLE_BASE/f"gp0-pga-mailbox-{a.new_code}-vfo446.bin"
    require(a.new_code==12 and candidate['sha256']=='6a0391ea856f770ad07941b90c19e7dd1ac09cb2a0570c0f1bd70545dcd89b55',
            'Expected exact qualified meter source digest')
    require(source.is_file() and
            hashlib.sha256(source.read_bytes()).hexdigest()==candidate['sha256']
            and len(source.read_bytes())==candidate['bytes']
            and candidate['estimated_scratch_headroom_bytes']>=4740
            and candidate['target_vfo_hz']==446000000
            and candidate['module_api_level']==30,
            'New code digest, arena budget or VFO guard mismatch')
    expected_name='GP0 PGA MTR'
    require(k6mod.module_name(source.read_bytes())==expected_name,
            'Unexpected embedded module name')
    bundle_dir=BUNDLE_BASE/'bundle-meter-pga12'
    require(bundle_dir.is_dir(),'Create checked module-bundle before switching radio to cable mode')
    bundle=load_bundle(str(bundle_dir))
    entry=bundle['library'][0]
    require(len(bundle['library'])==1
            and entry['level']==30 and entry['resources']['ram_scratch_bytes']==4740
            and entry.get('slot') is None and
            Path(entry['path']).read_bytes().startswith(source.read_bytes())
            and len(Path(entry['path']).read_bytes())==source.stat().st_size+16
            and Path(entry['path']).read_bytes()[-16:-12]==b'K6RS',
            'Wrong bundle source or resource declaration')
    entry['slot']=SLOT
    global_lock=Path.home()/'.cache/flux/bench.lock'
    global_lock.parent.mkdir(parents=True,exist_ok=True)
    with global_lock.open('a+b') as glock:
        fcntl.flock(glock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with serial_lock(PORT,operation=f'guarded GP0 mailbox slot25 swap PGA {a.new_code}'):
            s=serial.Serial(port=None,baudrate=115200,timeout=.05,
                            write_timeout=.4,exclusive=True)
            s.dtr=False;s.rts=True;s.port=PORT
            try:
                s.open();s.dtr=False;s.rts=True
                l=LiveLink(s,timeout=2)
                info=l.info();state=l.status();caps=l.module_capabilities()
                require(info['build_id'] and info['build_id'].hex()==BUILD
                        and info['arena']==12800 and info['protocol']==5
                        and caps['cable_only'] and caps['module_api_max']==30
                        and state['standby_idle'] and not state['transmitting']
                        and not state['sleeping'] and state['battery_volts']>=7.8
                        and all(v['hz']==446000000 and v['mode']=='FM' for v in state['vfos']),
                        'Radio not compatible, idle or on guarded test VFO')
                require(l.read(0xf000,4096)==snap[0xf000:0x10000],
                        'Calibration changed since preflash backup')
                start_dir=l.library_directory()
                require(len(start_dir)==28 and SLOT in start_dir
                        and {k:v for k,v in start_dir.items() if k!=SLOT}==original,
                        'Original packed library object extents not preserved')
                prior=l.library_read(SLOT,start_dir[SLOT][1])
                require(hashlib.sha256(prior).hexdigest()==old_sha
                        and prior[:4]==b'K6M'+bytes([1])
                        and prior[12]==30 and prior[13]==1 and prior[15]==25,
                        'Prior installed slot25 module image not exactly the expected one')
                print('METER_SWAP_PRECHECK',json.dumps({
                    'from_sha':old_sha,'new_code':a.new_code,
                    'old_module':k6mod.module_name(prior[16:-8]),
                    'new_module':expected_name,'objects':len(start_dir)}),flush=True)
                c=Cable(s,lambda *x,**k:print('CABLE',*x,flush=True),timeout=3)
                c.read=MethodType(lambda self,addr,n,window=8,progress=None:
                                 CpsLink.read(self,addr,n,window=1,progress=progress),c)
                require(c.handshake(CABLE_HANDSHAKE,wait=4.5,gap=.35),
                        'No AIOC cable handshake: no write')
                cap=c.capabilities()
                require(cap['module_api_max']==30 and cap['cable_only']
                        and c.library_directory()==start_dir
                        and hashlib.sha256(c.library_read(SLOT,len(prior))).hexdigest()==old_sha,
                        'Cable mode no longer agrees with live slot25 readback')
                load(c,bundle,None,Serials(),
                     log=lambda *x,**k:print('LOAD',*x,flush=True),
                     only={SLOT},verify=True,skip_key_check=True)
                after=c.library_directory()
                require(len(after)==28 and SLOT in after
                        and {k:v for k,v in after.items() if k!=SLOT}==original,
                        'Original KUL2 object extents changed during module replacement')
                current=c.library_read(SLOT,after[SLOT][1])
                require(current[:4]==b'K6M'+bytes([1]) and
                        current[12]==30 and current[13]==1 and current[15]==25 and
                        k6mod.module_name(current[16:-8])==expected_name and
                        hashlib.sha256(current).hexdigest()!=old_sha,
                        'Replacement module on-radio readback invalid')
                new_sha=hashlib.sha256(current).hexdigest()
                print('METER_SWAP_WRITTEN_AND_CABLE_READBACK',new_sha,flush=True)
                c.end()
                time.sleep(1.25)
                l=LiveLink(s,timeout=2)
                for attempt in range(8):
                    try:
                        end_info=l.info();end_state=l.status();break
                    except (InstallError,OSError):
                        if attempt==7:raise
                        time.sleep(.4)
                require(end_info['build_id'] and end_info['build_id'].hex()==BUILD
                        and end_info['arena']==12800 and end_state['standby_idle']
                        and not end_state['transmitting'],
                        'After replacement, physical radio not in expected RX standby')
                require(l.read(0xf000,4096)==snap[0xf000:0x10000],
                        'After module replacement, calibration changed')
                require(l.library_directory()==after,
                        'After module replacement, packed library directory changed')
                report={
                  'status':'PASS','radio_build':BUILD,'installed_slot':SLOT,
                  'module_name':expected_name,'api_level':30,
                  'pga_code':a.new_code,
                  'module_envelope_sha256':new_sha,
                  'module_source_sha256':candidate['sha256'],
                  'previous_envelope_sha256':old_sha,
                  'new_library_objects':28,
                  'other_objects_unchanged':True,'calibration_unchanged':True,
                  'radio_is_idle':True,'tx_sent':False,'module_executed':False}
                a.report.write_text(json.dumps(report,indent=2)+'\n')
                print('METER_SWAP_VERIFIED',json.dumps(report),flush=True)
            finally:
                if s.is_open:s.dtr=False;s.rts=True;s.close()

if __name__=='__main__':
    main()
