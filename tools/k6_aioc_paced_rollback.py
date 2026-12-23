#!/usr/bin/env python3
"""Only restore the precisely verified original MCU firmware from stock UPDATE.

AIOC CDC TX 1KiB write may overrun its firmware buffer. Send 64B slices with
6ms spacing (<10ms stock bootloader frame idle gap) and fail closed on the
first negative response. Never use this helper to flash experimental code.
"""
import hashlib
import json
from pathlib import Path
import serial
import sys
import time
import fcntl

sys.path.insert(0,'/storage5/dev/flux-gp0-pga-20261205/tools')
from k6_port_lock import serial_lock
from k6_build_identity import image_build_id
from k6_install import (BOOT_HELLO,BOOT_COUNT,BOOT_DATA,BOOT_END,ACK,
                        BOOT_PACKAGE,boot_frame,boot_call,boot_answer)
from k6_live import LiveLink

P="/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04"
IMAGE=Path('/home/tyler/flux-bench/tx35-pa-apc-points-20261201/original-firmware-d51e645b7196bbc0.bin')
SNAPSHOT=Path('/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/spi-current-20261205.bin')
BUILD="d51e645b7196bbc0"
HASH="2f839cbefafac6fa590a0a49e7cb963ba6cef6883b446808cb091e575f295665"
SPIHASH="e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f"

def restore_exact_baseline():
    assert hashlib.sha256(IMAGE.read_bytes()).hexdigest()==HASH
    assert image_build_id(IMAGE.read_bytes())==BUILD
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()==SPIHASH

    binary=IMAGE.read_bytes()
    n=(len(binary)+BOOT_PACKAGE-1)//BOOT_PACKAGE
    assert n==102
    bench=Path.home()/".cache/flux/bench.lock"
    with bench.open('a+b') as lock:
     fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
     with serial_lock(P,operation='paced 64-byte AIOC baseline MCU recovery from stock UPDATE'):
      s=serial.Serial(port=None,baudrate=115200,timeout=.025,write_timeout=.5,exclusive=True)
      s.dtr=False;s.rts=True;s.port=P
      try:
       s.open();s.dtr=False;s.rts=True
       s.reset_input_buffer()
       boot_call(s,BOOT_HELLO,0,b"BOOTLOADER",retries=1,timeout=1)
       print('BOOT_HELLO_ACK',flush=True)
       boot_call(s,BOOT_COUNT,0,bytes([n]),retries=1,timeout=1)
       print('BOOT_COUNT_ACK',n,flush=True)
       for seq in range(n):
        frame=boot_frame(BOOT_DATA,seq,binary[seq*BOOT_PACKAGE:(seq+1)*BOOT_PACKAGE].ljust(BOOT_PACKAGE,b'\0'))
        assert len(frame)==1032
        s.reset_input_buffer()
        for start in range(0,len(frame),64):
         sent=s.write(frame[start:start+64])
         if sent!=len(frame[start:start+64]):raise RuntimeError('short serial write')
         if start+64<len(frame):time.sleep(.006)
        response=boot_answer(s,2.0)
        if response!=(BOOT_DATA,ACK):
         raise RuntimeError('PACED_BOOT_DATA_UNACCEPTED: seq='+str(seq)+' reply='+repr(response)+
                            '; stop without trying another image; use direct cable for recovery')
        if seq%8==7 or seq==n-1:
         print('PACED_BASELINE_RESTORE_ACK',seq+1,n,flush=True)
       print('COMPLETE_BASELINE_IMAGE_ACCEPTED',flush=True)
       boot_call(s,BOOT_END,0,b'',retries=2,timeout=2,quiet_ok=True)
       print('BOOT_END_SENT',flush=True)
       time.sleep(1.4)
       s.baudrate=115200;s.reset_input_buffer()
       for i in range(14):
        try:
         l=LiveLink(s,timeout=1.1)
         info=l.info();st=l.status()
         if not info['build_id'] or info['build_id'].hex()!=BUILD:
          raise RuntimeError('booted unexpected image')
         if not st['standby_idle'] or st['transmitting']:
          raise RuntimeError('unexpected RF TX or nonidle state after recovery')
         if l.read(0xf000,4096)!=SNAPSHOT.read_bytes()[0xf000:0x10000]:
          raise RuntimeError('recovery altered factory calibration')
         print('BASELINE_RESTORED_LIVE_VERIFIED',json.dumps({
           'build':info['build_id'].hex(),'arena':info['arena'],
           'battery_volts':st['battery_volts'],'freq_hz':[v['hz'] for v in st['vfos']],
           'transmitting':st['transmitting'],'factory_calibration_unchanged':True}),flush=True)
         break
        except (OSError,serial.SerialException) as e:
         if i==13:raise
         time.sleep(.4)
       else:raise RuntimeError('Radio did not return after accepted baseline write')
      finally:
       if s.is_open:s.dtr=False;s.rts=True;s.close()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--stock-update-confirmed',action='store_true')
    args=parser.parse_args()
    if not (args.execute and args.stock_update_confirmed):
        parser.error('Recovery requires explicit --execute --stock-update-confirmed')
    restore_exact_baseline()
