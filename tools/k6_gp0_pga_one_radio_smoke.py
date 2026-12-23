#!/usr/bin/env python3
"""One K6, one AIOC: 2.6-second held-PTT RF smoke, guarded and RX recorded.

Requires prior physically verified 446MHz GP0 RAW AIR slot25, selected
on the radio's native Catalog (11/12). AIOC USB HID GPIO3 keys physical
PTT for no more than 2.6s; SDR records independent IQ. The module owns
GP0 and native-FSK transmitter timing. Long/86-packet tests are NOT
authorized by this short smoke-test program.

Single-use experiment. Fail closed if menu screenshot changed, radio
mismatched, SDR missing, HID status unexpected or serial busy. No
reboot, firmware flash, library mutation or radio retune.
"""
from __future__ import annotations
import fcntl
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import serial
import signal
import subprocess
import sys
import time
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'tools'
HID_TOOLS=Path('/storage5/dev/flux-tx35-driver-20261201/tools')
sys.path.insert(0,str(HID_TOOLS))
sys.path.insert(0,str(TOOLS))
from k6_port_lock import serial_lock
from k6_live import LiveLink
from k6_aioc_hid_ptt import discover_hid,write_gpio,REPORT_OFF,REPORT_ON
from k6_aioc_hid_config_read import query
from k6_gp0_popcount_air_rx import RtlReceiver,capture_iq
from k6_gp0_popcount_air import parse_iq_complex64
from k6_user_store_migrate import BASE,END,locations

BASE_DIR=Path('/home/tyler/flux-bench/sotto-aioc-20261205')
EVIDENCE=BASE_DIR/'backup-before-pga'
PORT='/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04'

def aioc_playback_device(port=PORT, *, sound_root=Path('/sys/class/sound'),
                         tty_root=Path('/sys/class/tty')):
    """Find the ALSA card on the *same USB device* as our unique AIOC CDC port.

    Never use plughw:4 or name-only matching: a second AIOC or a USB
    reconnect can silently send the signal to the wrong physical radio.
    """
    tty=Path(port).resolve()
    iface=(tty_root/tty.name/'device').resolve()
    usb=iface.parent
    if not (usb/'idVendor').is_file() or (usb/'idVendor').read_text().strip()!='1209' \
            or (usb/'idProduct').read_text().strip()!='7388' \
            or (usb/'serial').read_text().strip()!='e6af84bd':
        raise RuntimeError('Expected unique AIOC tty/USB VID:PID/serial not present')
    cards=[]
    for card in sound_root.glob('card[0-9]*'):
        device=(card/'device').resolve()
        if device.parent==usb and (card/'id').is_file() and \
                (card/'id').read_text().strip()=='AllInOneCable':
            cards.append(int(card.name[4:]))
    if len(cards)!=1:
        raise RuntimeError(f'Exactly one ALSA playback card required on AIOC e6af84bd; found {cards}')
    return f'plughw:{cards[0]},0'
MENU_REF=EVIDENCE/'gp0-ui-catalog-near-end-20261205.png'
MODULE_REPORT=EVIDENCE/'gp0-raw-baseline-install-report.json'
MODULE_SHA256='a2b3bb3b66f8b968f98e7f83f55e33ace768c320b321cb59bac3546d68a98dd9'
MODULE_NAME='GP0 RAW AIR'
SPI=EVIDENCE/'spi-current-20261205.bin'
CODE_ID='e966028bfd0b617e'
SPI_HASH='e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f'
HOLD=2.6
RX_SECONDS=10
PTT_WATCHDOG=4.0
MAX_TEST_HOLD=3.0
AUDIO_WAV=None
SESSION_KIND='short'
TAG='gp0-raw-air-short-smoke-20261205-02'
IQ=EVIDENCE/(TAG+'.c64')
METADATA=EVIDENCE/(TAG+'.rx.json')
RUN=EVIDENCE/(TAG+'.run.json')
MARKER=EVIDENCE/(TAG+'.one-shot-consumed')
READY=EVIDENCE/(TAG+'.receiver-ready.json')


def actual_pixels(screen):
    assert len(screen)==1024
    px=bytearray(128*64)
    for page in range(8):
        for x in range(128):
            word=screen[page*128+x]
            for bit in range(8):
                px[(page*8+bit)*128+x]=255 if word & (1<<bit) else 0
    return bytes(px)


def receiver_worker(pipe,*,iq_path,metadata_path,seconds,tag):
    iq_path=Path(iq_path)
    metadata_path=Path(metadata_path)
    receiver=None
    try:
        receiver=RtlReceiver(0,freq_hz=446000000)
        pipe.send({'ready':True,'rate':1_024_000,'center_hz':445_875_000,
                   'tag':tag,'capture_seconds':seconds})
        iq,meta=capture_iq(receiver,seconds,fine_offset_hz=-31_300,rf_hz=446000000)
        with iq_path.open('xb') as f:f.write(iq.tobytes())
        meta['iq_file']=str(iq_path)
        meta['requested_tag']=tag
        try:
            parsed,summary=parse_iq_complex64(iq_path)
            meta.update(summary)
            meta['accepted_frames']=len([x for x in parsed if x is not None])
            meta['decoded_sequences']=[int(x['seq']) for x in parsed if x is not None]
        except Exception as e:
            meta.update(accepted_frames=0,receiver_error=str(e))
        with metadata_path.open('x') as f:f.write(json.dumps(meta,indent=2)+'\n')
        print('RX_PHYSICAL_RESULT',json.dumps(meta),flush=True)
    except BaseException as e:
        print('RX_CAPTURE_FAILED',repr(e),flush=True)
        if receiver is None:
            try:pipe.send({'ready':False,'error':repr(e)})
            except OSError:pass
        raise
    finally:
        if receiver:receiver.close()
        pipe.close()


def send_menu_key():
    with serial_lock(PORT,operation='one-time module UI launch, never live module runner'):
        s=serial.Serial(port=None,baudrate=115200,timeout=.07,write_timeout=.3,exclusive=True)
        s.dtr=False;s.rts=True;s.port=PORT
        try:
            s.open();s.dtr=False;s.rts=True
            l=LiveLink(s,timeout=2)
            info=l.info();st=l.status()
            if not info['build_id'] or info['build_id'].hex()!=CODE_ID:
                raise RuntimeError('Unexpected MCU build')
            if st['transmitting'] or st['battery_volts']<7.8 or any(v['hz']!=446000000 for v in st['vfos']):
                raise RuntimeError('Wrong radio TX/battery/VFO state')
            # Catalog holds the radio busy for bulk SPI reads. Instead,
            # validate the immutable cable-mode install/readback evidence.
            report=json.loads(MODULE_REPORT.read_text())
            if (report.get('status')!='PASS' or report.get('radio_build')!=CODE_ID
                or report.get('installed_slot')!=25 or report.get('api_level')!=30
                or report.get('module_name')!=MODULE_NAME
                or report.get('module_envelope_sha256')!=MODULE_SHA256):
                raise RuntimeError('No verified physical expected GP0 module install readback')
            got=actual_pixels(l.screenshot())
            ref=Image.open(MENU_REF).convert('L').resize((128,64),Image.Resampling.NEAREST).tobytes()
            if got!=ref:
                raise RuntimeError('Catalog selection does not match verified GP0 RAW AIR screenshot; no launch')
            print('CATALOG_SELECTED_VERIFIED',MODULE_NAME,'11_OF_12',flush=True)
            reply=l.virtual_key('MENU')
            if not reply['queued']:raise RuntimeError('Module launch key not accepted')
            print('MODULE_MENU_RUN_QUEUED',flush=True)
        finally:
            if s.is_open:s.dtr=False;s.rts=True;s.close()


def do_smoke():
    if not (0.15<=HOLD<=MAX_TEST_HOLD and PTT_WATCHDOG>=HOLD+1
            and PTT_WATCHDOG<=24.0 and RX_SECONDS>=HOLD+5):
        raise RuntimeError('Invalid bounded PTT/radio/receiver timing')
    if AUDIO_WAV is not None and (not AUDIO_WAV.is_file() or AUDIO_WAV.stat().st_size>3_000_000):
        raise RuntimeError('Invalid audio test WAV')
    if any(p.exists() for p in (IQ,METADATA,RUN,MARKER,READY)):
        raise FileExistsError('One-shot GP0 smoke evidence exists; do not rerun blindly')
    if not MENU_REF.is_file():raise RuntimeError('Missing physical GP0 menu reference screenshot')
    raw=SPI.read_bytes()
    if len(raw)!=2097152 or hashlib.sha256(raw).hexdigest()!=SPI_HASH:
        raise RuntimeError('Backup invalid before physical experiment')
    d=locations(raw[BASE:END])
    if 25 in d or len(d)!=27:raise RuntimeError('Unverified original KUL2 backup')
    node=discover_hid('e6af84bd')['node']
    lock=Path.home()/'.cache/flux/bench.lock'
    lock.parent.mkdir(exist_ok=True,parents=True)
    with lock.open('a+b') as file:
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        parent,child=mp.Pipe(duplex=False)
        worker=mp.Process(target=receiver_worker,args=(child,),
                          kwargs={'iq_path':str(IQ),'metadata_path':str(METADATA),
                                  'seconds':float(RX_SECONDS),'tag':TAG},daemon=False)
        worker.start();child.close()
        armed=False
        watchdog_old=None
        audio_proc=None
        fd=None
        try:
            if not parent.poll(7):raise RuntimeError('SDR did not open before radio launch')
            response=parent.recv()
            if response.get('ready')!=True:
                raise RuntimeError('SDR receiver failed: '+repr(response))
            READY.write_text(json.dumps(response)+'\n')
            if (time.time()-READY.stat().st_mtime>4 or
                response['center_hz']!=445875000 or response.get('tag')!=TAG
                or response.get('capture_seconds')!=RX_SECONDS):
                raise RuntimeError('SDR receiver not freshly monitoring 446MHz')
            print('SDR_READY',response,flush=True)
            # The menu's last key press only QUEUES physical local catalog
            # execution; LIVE_ACTIVE remains None (not the live runner).
            send_menu_key()
            if AUDIO_WAV is not None:
                audio_proc=subprocess.Popen(['aplay','-q','-D',aioc_playback_device(),str(AUDIO_WAV)],
                                            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                time.sleep(.28)
                if audio_proc.poll() is not None:
                    raise RuntimeError('AIOC audio playback failed before PTT: '+str(audio_proc.stderr.read()[-350:]))
                print('AIOC_MIC_DAC_TEST_TONE_PLAYING',AUDIO_WAV.name,flush=True)
            else:
                time.sleep(.35)
            if subprocess.run(['fuser','-s',os.path.realpath(PORT)],timeout=3).returncode!=1:
                raise RuntimeError('AIOC serial endpoint still open; cannot assert HID PTT')
            fd=os.open(node,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
            magic,cfg,old=(query(fd,i) for i in (0,0x24,0xd0))
            if magic!=0x434f4941 or cfg!=0x404 or old & 0x10000:
                raise RuntimeError('HID hardware identity, source or released state invalid')
            write_gpio(fd,REPORT_OFF)
            if query(fd,0xd0)&0x10000:raise RuntimeError('HID OFF failed')
            # Consume unique marker *before* any PTT ON packet.
            MARKER.open('x').write(f'Single {SESSION_KIND} {HOLD}s PTT test consumed; never rerun.\n')
            print('HID_RF_PTT_PREFLIGHT_VALID',flush=True)
            old_handler=signal.getsignal(signal.SIGALRM)
            def expired(signum,frame):
                raise TimeoutError(f'{PTT_WATCHDOG}s PTT OFF watchdog expired')
            signal.signal(signal.SIGALRM,expired)
            signal.setitimer(signal.ITIMER_REAL,PTT_WATCHDOG)
            try:
                armed=True
                write_gpio(fd,REPORT_ON)
                time.sleep(.06)
                if not (query(fd,0xd0)&0x10000):raise RuntimeError('AIOC did not assert physical PTT')
                print('HID_PTT_ASSERTED',SESSION_KIND,flush=True)
                deadline=time.monotonic()+HOLD-.06
                while time.monotonic()<deadline:
                    if not worker.is_alive():
                        raise RuntimeError('SDR receiver stopped during held PTT; dekey immediately')
                    time.sleep(min(.20,max(0.0,deadline-time.monotonic())))
            finally:
                # Critically dekey on every exception or interrupt.
                write_gpio(fd,REPORT_OFF)
                time.sleep(.07)
                if query(fd,0xd0)&0x10000:
                    raise RuntimeError('CRITICAL: AIOC HID PTT still asserted')
                print('HID_PTT_RELEASED_AND_HARDWARE_VERIFIED',flush=True)
                armed=False
                signal.setitimer(signal.ITIMER_REAL,0)
                signal.signal(signal.SIGALRM,old_handler)
            # Existing radio's native TX watchdog also bounds its own TX
            # lease; this software test never requests more than 2.6s.
            payload={'tag':TAG,'ptt_seconds':HOLD,'frequency_hz':446000000,
                     'module_slot':25,'module_name':MODULE_NAME,
                     'module_envelope_sha256':MODULE_SHA256,
                     'module_launch':'local_catalog_virtual_key',
                     'module_live_runner_used':False,'test_kind':SESSION_KIND,
                     'audio_wav':str(AUDIO_WAV) if AUDIO_WAV is not None else None,
                     'hid_ptt_status_on_verified':True,'hid_ptt_status_off_verified':True,
                     'sdr_ready_verified':True,'dummy_load_operator_confirmed':True,
                     'load_rating_independently_verified':False,
                     'note':'Physical native-FSK module test; full 86-packet proof requires 86 CRC-valid frames.'}
            RUN.write_text(json.dumps(payload,indent=2)+'\n')
            print('PHYSICAL_GP0_TEST_PTT_RELEASED',json.dumps(payload),flush=True)
        finally:
            if audio_proc is not None:
                if audio_proc.poll() is None:audio_proc.terminate()
                try:audio_proc.wait(timeout=3)
                except subprocess.TimeoutExpired:audio_proc.kill();audio_proc.wait(timeout=3)
            if fd is not None:
                try:write_gpio(fd,REPORT_OFF)
                except Exception as exc:print('CRITICAL_OFF_ERROR',repr(exc),flush=True)
                os.close(fd)
            if worker.is_alive():
                worker.join(timeout=max(27, RX_SECONDS*2+12))
            if worker.is_alive():
                print('WARNING_RX_WORKER_TIMEOUT',flush=True)
                worker.terminate();worker.join(timeout=2)
            parent.close()
            print('SDR_CHILD_EXIT',worker.exitcode,flush=True)
            if worker.exitcode!=0:
                raise RuntimeError('SDR acquisition failed; no complete recording claimed')


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--dummy-load-confirmed',action='store_true')
    a=p.parse_args()
    if not (a.execute and a.dummy_load_confirmed):
        p.error('Physical PTT requires --execute --dummy-load-confirmed')
    do_smoke()
