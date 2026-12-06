#!/usr/bin/env python3
"""One-shot real K6 AIOC->PGA12->GP0 meter run on the confirmed dummy load.

Radio is idle while serial is open; AIOC audio can run through keyed RX/TX.
The Catalog launches the bounded 2.4s PA-off diagnostic lease locally, not
through the conflicting live serial module runner. It sends NO raw FSK data.
Host holds HID PTT for <=1.8s and retrieves CRC-bound summary in RX standby.
Refuses unknown image/module/menu/backup/HID, reruns, and unverified PTT OFF.
"""
from __future__ import annotations
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import serial
import signal
import subprocess
import sys
import time
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(Path('/storage5/dev/flux-tx35-driver-20261201/tools')))
sys.path.insert(0,str(ROOT/'tools'))
from k6_port_lock import serial_lock
from k6_live import LiveLink,MIC_RESULT
from k6_gp0_pga_one_radio_smoke import PORT,aioc_playback_device,actual_pixels,SPI,SPI_HASH,EVIDENCE,CODE_ID
from k6_user_store_migrate import BASE,END,locations
from k6_aioc_hid_ptt import discover_hid,write_gpio,REPORT_ON,REPORT_OFF
from k6_aioc_hid_config_read import query
from k6_gp0_pga_mailbox import decode_mailbox

SLOT=25
EXPECTED_SHA='ce2809b2a6c859836f35c38dd00e186972ccf88ef2a932ae720ef3407737af39'
INSTALL_REPORT=EVIDENCE/'gp0-pga12-mailbox-install-20261205-01.json'
SCREEN=EVIDENCE/'gp0-ui-catalog-meter-selected-20261205.png'
HOLD=1.8
TIMEOUT=3.8

def approved_live(link,original,*,require_standby=False):
    info=link.info();st=link.status();caps=link.module_capabilities()
    if not (info['build_id'] and info['build_id'].hex()==CODE_ID and
            info['arena']==12800 and caps['module_api_max']==30 and
            not st['transmitting'] and
            not st['sleeping'] and st['battery_volts']>=7.8 and
            all(x['hz']==446000000 and x['mode']=='FM' for x in st['vfos'])):
        raise RuntimeError('Radio version, battery, VFO or non-TX state rejected')
    if require_standby and not st['standby_idle']:
        raise RuntimeError('Catalog still busy; cannot safely verify SPI')
    if st['standby_idle']:
        catalog=link.library_directory()
        if not(len(catalog)==28 and SLOT in catalog and
               {k:v for k,v in catalog.items() if k!=SLOT}==original):
            raise RuntimeError('Original 27 KUL2 library objects or slot25 changed')
    report=json.loads(INSTALL_REPORT.read_text())
    if not(report.get('status')=='PASS' and report.get('module_envelope_sha256')==EXPECTED_SHA
           and report.get('other_objects_unchanged') and report.get('calibration_unchanged')):
        raise RuntimeError('Missing exact module physical readback evidence')
    if st['standby_idle'] and link.read(0xf000,4096)!=SPI.read_bytes()[0xf000:0x10000]:
        raise RuntimeError('Factory calibration changed; no PTT')
    return info,st

def select_meter_in_catalog(l):
    def pixels(name):
        return Image.open(EVIDENCE/name).convert('L').resize((128,64),Image.Resampling.NEAREST).tobytes()
    expected=pixels(SCREEN.name)
    if actual_pixels(l.screenshot())==expected:return
    state=l.status()
    if not state['standby_idle'] or state['transmitting']:
        raise RuntimeError('Unknown non-standby LCD; do not navigate or key')
    if not l.virtual_key('MENU').get('queued'):
        raise RuntimeError('Cannot open Catalog navigation')
    time.sleep(.28)
    current=actual_pixels(l.screenshot())
    if current==pixels('gp0-menu-open-20261205.png'):
        for _ in range(2):
            if not l.virtual_key('DOWN').get('queued'):
                raise RuntimeError('Menu DOWN rejected')
            time.sleep(.2)
        if actual_pixels(l.screenshot())!=pixels('gp0-ui-choose-catalog-20261205.png'):
            raise RuntimeError('Top-level Catalog selection mismatch')
    elif current!=pixels('gp0-ui-choose-catalog-20261205.png'):
        raise RuntimeError('Persisted top-level Menu state unknown')
    if not l.virtual_key('MENU').get('queued'):
        raise RuntimeError('Cannot enter Catalog')
    time.sleep(.3)
    current=actual_pixels(l.screenshot())
    if current==expected:return # Persisted 11/12 cursor
    if current!=pixels('gp0-ui-catalog-20261205.png'):
        raise RuntimeError('Catalog cursor is neither 1/12 nor verified 11/12')
    for _ in range(10):
        if not l.virtual_key('DOWN').get('queued'):
            raise RuntimeError('Catalog DOWN rejected')
        time.sleep(.16)
    if actual_pixels(l.screenshot())!=expected:
        raise RuntimeError('MTR is not the verified Catalog entry 11/12')


def open_safe():
    s=serial.Serial(port=None,baudrate=115200,timeout=.07,write_timeout=.3,exclusive=True)
    s.dtr=False;s.rts=True;s.port=PORT;s.open();s.dtr=False;s.rts=True
    return s

def trial(tag,wav):
    if not (2<=len(tag)<=90 and all(c.islower() or c.isdigit() or c=='-' for c in tag)):
        raise ValueError('Use unique lowercase/digit/dash evidence tag')
    marker=EVIDENCE/(tag+'.one-shot-consumed')
    report_path=EVIDENCE/(tag+'.result.json')
    if marker.exists() or report_path.exists():raise FileExistsError('Tag already consumed; no repeated PTT')
    if not SCREEN.is_file() or not wav.is_file() or wav.stat().st_size>3_000_000:
        raise RuntimeError('Missing Catalog LCD reference or approved AIOC audio')
    src=SPI.read_bytes()
    if len(src)!=2097152 or hashlib.sha256(src).hexdigest()!=SPI_HASH:
        raise RuntimeError('Stored full SPI image digest changed')
    original=locations(src[BASE:END]);
    if len(original)!=27 or SLOT in original:raise RuntimeError('Baseline SPI KUL2 invalid')
    audio=aioc_playback_device()
    hid=discover_hid('e6af84bd')['node']
    lock=Path.home()/'.cache/flux/bench.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    with lock.open('a+b') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with serial_lock(PORT,operation='verify and queue PGA12 meter without serial runner'):
            s=open_safe()
            try:
                l=LiveLink(s,timeout=2)
                _,before=approved_live(l,original)
                select_meter_in_catalog(l)
                print('METER_CATALOG_AND_RADIO_PRECHECK_PASSED',before['battery_volts'],flush=True)
                response=l.virtual_key('MENU')
                if response.get('queued') is not True:raise RuntimeError('Meter launch rejected')
                print('METER_LAUNCH_QUEUED',flush=True)
            finally:s.close()
        proc=None;fd=None
        try:
            proc=subprocess.Popen(['aplay','-q','-D',audio,str(wav)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            time.sleep(.28)
            if proc.poll() is not None:
                raise RuntimeError('AIOC WAV playback failed '+str(proc.stderr.read()[-200:]))
            if subprocess.run(['fuser','-s',os.path.realpath(PORT)],timeout=3).returncode!=1:
                raise RuntimeError('Serial owner active, cannot key HID PTT')
            fd=os.open(hid,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
            magic,mode,old=[query(fd,n) for n in (0,0x24,0xd0)]
            if magic!=0x434f4941 or mode!=0x404 or old&0x10000:
                raise RuntimeError('AIOC HID identity/PTT source/released state changed')
            write_gpio(fd,REPORT_OFF)
            if query(fd,0xd0)&0x10000:raise RuntimeError('AIOC PTT OFF readback failed')
            # Consume unique tag BEFORE any key down, including failed attempts.
            marker.open('x').write('PGA12 one-shot 1.8s HID hold; do not automatically repeat\n')
            previous=signal.getsignal(signal.SIGALRM)
            def timeout_handler(signum,frame):raise TimeoutError('PTT safety watchdog elapsed')
            signal.signal(signal.SIGALRM,timeout_handler)
            signal.setitimer(signal.ITIMER_REAL,TIMEOUT)
            try:
                write_gpio(fd,REPORT_ON)
                time.sleep(.06)
                if not query(fd,0xd0)&0x10000:
                    raise RuntimeError('AIOC physical PTT did not assert')
                print('HID_PTT_ON',flush=True)
                deadline=time.monotonic()+HOLD-.06
                while time.monotonic()<deadline:
                    if proc.poll() is not None:
                        raise RuntimeError('Audio playback ended while PTT held')
                    time.sleep(min(.12,max(0,deadline-time.monotonic())))
            finally:
                write_gpio(fd,REPORT_OFF)
                time.sleep(.07)
                if query(fd,0xd0)&0x10000:
                    raise RuntimeError('CRITICAL physical PTT still asserted')
                print('HID_PTT_OFF_HARDWARE_CONFIRMED',flush=True)
                signal.setitimer(signal.ITIMER_REAL,0)
                signal.signal(signal.SIGALRM,previous)
            time.sleep(.35)
            with serial_lock(PORT,operation='RX-only post-meter serial result read'):
                s=open_safe()
                try:
                    l=LiveLink(s,timeout=2)
                    _,after=approved_live(l,original)
                    # MIC_RESULT and SPI reads are deliberately rejected
                    # while the Catalog holds the bulk SPI bus. Return to
                    # normal VFO standby BEFORE reading the saved result.
                    if not after['standby_idle']:
                        expected=Image.open(SCREEN).convert('L').resize((128,64),Image.Resampling.NEAREST).tobytes()
                        if actual_pixels(l.screenshot())!=expected:
                            raise RuntimeError('Module has not returned to known Catalog UI')
                    for _ in range(3):
                        if after['standby_idle']:break
                        ack=l.virtual_key('EXIT')
                        if not ack.get('queued'):raise RuntimeError('Cannot exit Catalog after PTT')
                        time.sleep(.23)
                        after=l.status()
                    _,after=approved_live(l,original,require_standby=True)
                    result=decode_mailbox(l.request(MIC_RESULT))
                    if not result.get('available') or result['gp0_groups']!=4096:
                        raise RuntimeError('No verified complete 4096-group PGA12 result; no retry')
                    result.update({'tag':tag,'stimulus_wav':str(wav),
                         'stimulus_sha256':hashlib.sha256(wav.read_bytes()).hexdigest(),
                         'ptt_host_hold_s':HOLD,'hid_ptt_released':True,
                         'before_battery_volts':before['battery_volts'],
                         'after_battery_volts':after['battery_volts'],
                         'original_27_objects_unchanged':True,
                         'calibration_unchanged':True,
                         'module_envelope_sha256':EXPECTED_SHA,
                         'actual_continuous_speech_qualified':False})
                    with report_path.open('x') as dst:json.dump(result,dst,indent=2,sort_keys=True)
                    print('PHYSICAL_AIOC_PGA12_METER_RESULT',json.dumps(result,sort_keys=True),flush=True)
                finally:s.close()
        finally:
            if fd is not None:
                try:write_gpio(fd,REPORT_OFF)
                except Exception as e:print('CRITICAL_HID_OFF_ERROR',repr(e),flush=True)
                os.close(fd)
            if proc:
                if proc.poll() is None:proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tag',required=True)
    p.add_argument('--audio-wav',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--dummy-load-confirmed',action='store_true')
    a=p.parse_args()
    if not(a.execute and a.dummy_load_confirmed):p.error('Physical experiment requires --execute --dummy-load-confirmed')
    trial(a.tag,a.audio_wav)
if __name__=='__main__':main()
