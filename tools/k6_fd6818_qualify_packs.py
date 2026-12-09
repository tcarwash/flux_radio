#!/usr/bin/env python3
"""Read-only post-install qualification of orange FD6818 Flux Scan+Designer packs.

Reads the actual module bytes and typed theme before and after a serial END
reboot. No module installs, NOR writes, or PTT. Targets only 2bbaa2ec.
"""
from pathlib import Path
import hashlib
import json
import os
import serial
import sys
import time
from k6_install import Cable,CABLE_HANDSHAKE

PORT='/dev/serial/by-id/usb-AIOC_All-In-One-Cable_2bbaa2ec-if04'
DEVICE='/dev/ttyACM2'
ROOT=Path.home()/'radio-backups/k6-orange-v022/firmware-full-20261208-1852/physical-qualification'


def readback(label):
    if os.path.realpath(PORT)!=DEVICE:
        raise RuntimeError('orange AIOC identity mismatch')
    s=serial.Serial(port=None,baudrate=115200,timeout=.006,write_timeout=2,
                    exclusive=True,rtscts=False,dsrdtr=False)
    s.dtr=False;s.rts=False;s.port=PORT
    with s:
        c=Cable(s,log=lambda *a,**kw:None)
        if not c.handshake(CABLE_HANDSHAKE,wait=9):
            raise RuntimeError(f'{label}: cable handshake failed')
        info=c.info();caps=c.capabilities();directory=c.library_directory()
        assert info['protocol']==5 and info['slots']==32
        assert caps['scanner'] and caps['designer'] and caps['module_api_max']==23
        assert caps['fsk_rx'] is False and caps['sotto'] is False
        assert {0,1,16}.issubset(set(directory))
        modules={}
        for slot,name,src in [(0,'SURF','surf'),(1,'EXPLORE','explore_scan')]:
            head=c.slot_head(slot)
            if head is None or head[1]!=name:
                raise RuntimeError(f'{label}: wrong module slot {slot}: {head}')
            payload=(ROOT/f'bundle-{src}/module.bin').read_bytes()
            stored=c.library_read(slot,16+len(payload)+24+8)
            assert stored[16:16+len(payload)]==payload,(label,src,'payload mismatch')
            modules[str(slot)]={'name':name,'code_sha256':hashlib.sha256(payload).hexdigest(),
                                'stored_bytes':len(stored)}
        theme=c.theme_at(16)
        if theme is None or theme[0]!='Flux Test' or theme[1]!=(ROOT/'flux-test.k6t').read_bytes():
            raise RuntimeError(f'{label}: wrong theme in slot 16')
        report={'step':label,'cable_proto':info['protocol'],'api':caps['module_api_max'],
                'scanner_capability':caps['scanner'],'designer_capability':caps['designer'],
                'directory_entries':len(directory),'slots':sorted(directory),
                'modules':modules,'theme':{'name':theme[0],
                    'sha256':hashlib.sha256(theme[1]).hexdigest(),'slot':16}}
        print(json.dumps(report,indent=2),flush=True)
        c.end() # Normal cable session close requests a radio reboot.
        return report


def main():
    first=readback('initial cable session')
    time.sleep(1.2)
    second=readback('after cable END reboot')
    assert first['modules']==second['modules']
    assert first['theme']==second['theme']
    assert first['slots']==second['slots']
    path=ROOT/'pack-install-persistence.json'
    path.write_text(json.dumps({'first':first,'after_reboot':second,'verified':True},indent=2)+'\n')
    print('PASS: SURF/EXPLORE/Flux Test persist and are byte-verified after reboot',flush=True)

if __name__=='__main__':main()
