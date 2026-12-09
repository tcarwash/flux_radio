#!/usr/bin/env python3
"""RX-only Data pack deployment on original FD6818; dry-run default.

Only the orange K6 AIOC (2bbaa2ec). The application carries compiler-enforced
factory-NOR write limits: [0x110000,0x190000), no TX, no full flash erase.
Existing KUL2 directory and installed modules persist on update.
The storage allowlist remains exactly the original bounded range. MCU calibration/font sectors are outside the write allowlist.
"""
from __future__ import annotations
import argparse, hashlib, json, os, struct
from pathlib import Path
import serial
from k6_boot_paced import PORT, DEVICE, APP_BASE, frame
from k6_fd6818_bench_flash import check_backups
from k6_fd6818_full_flash import transfer
from k6_install import Cable, CABLE_HANDSHAKE, CMD_END
from k6_update import catch_window
import time
from flux_k6_fd6818_full import OUT, LIMIT
from k6_flash_policy import flash_bytes

CANDIDATE=OUT/'profiles/base-scan-designer-data'
IMAGE=CANDIDATE/'flux-fd6818.bin'
EXPECTED_SHA='1645556fb2a7134fedd06bcab22fe7ec7e91e2fdd59881ef452d5da9cff4d9af'
EXPECTED_BYTES=114_340
EXPECTED_PAGES=112
BACKUP_ROOT=Path.home()/'radio-backups/k6-orange-v022/firmware-full-20261208-1852'
LOG_DIR=BACKUP_ROOT/'fd6818-rx-only-data-flash'


def prepare():
    if any(p.is_symlink() for p in [IMAGE,CANDIDATE/'size.txt',CANDIDATE/'full-build-receipt.json']):
        raise ValueError('refusing symlinked candidate files')
    image=IMAGE.read_bytes()
    digest=hashlib.sha256(image).hexdigest()
    if len(image)!=EXPECTED_BYTES or digest!=EXPECTED_SHA:
        raise ValueError('new Flux KUL2 image checksum/length mismatch; refusing flash')
    receipt=json.loads((CANDIDATE/'full-build-receipt.json').read_text())
    linked=flash_bytes((CANDIDATE/'size.txt').read_text())
    if len(image)!=linked or linked>LIMIT or receipt.get('image_bytes')!=len(image) or receipt.get('image_sha256')!=digest:
        raise ValueError('linked sections/receipt inconsistent')
    needed={'target':'k6-fd6818','profile':'base-scan-designer-data',
            'module_api_level':23,'rx_only_data_enabled':True,'fsk_tx_allowed':False,
            'tx_allowed':False,'module_install_allowed':True,
            'external_nor_writes_allowed':True,'calibration_writes_allowed':False,
            'stock_formatting_allowed':False,'hardware_flash_allowed':False,
            'external_nor_write_range':['0x110000','0x190000']}
    for name, expected in needed.items():
        if receipt.get(name)!=expected:raise ValueError(f'unsafe KUL2 candidate policy {name}')
    if receipt.get('packs')!=['base','scan','designer','data']:
        raise ValueError('pack selection differs from tested image')
    check_backups()
    stack,pc=struct.unpack_from('<II',image)
    if not (0x20001028<=stack<=0x20006000 and pc&1 and APP_BASE<=(pc&~1)<APP_BASE+1024):
        raise ValueError('invalid original K6 application vectors')
    pages=(len(image)+1023)//1024
    if pages!=EXPECTED_PAGES or pages>120:raise ValueError('unexpected bootloader page count')
    frames=[]
    for i in range(pages):
        packet=frame(3,i,image[i*1024:(i+1)*1024].ljust(1024,b'\0'))
        if len(packet)!=1032 or packet[2]!=i:raise ValueError('invalid bootloader frame')
        frames.append(packet)
    return image,frames,receipt


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--flash',action='store_true')
    a.add_argument('--accept-fd6818-rx-only-data',action='store_true')
    a.add_argument('--serial-update',action='store_true',help='use active Flux cable session to reboot and capture bootloader UPDATE handshake')
    a.add_argument('--port',default=PORT)
    args=a.parse_args()
    image,pages,receipt=prepare()
    print(f'Original FD6818 Flux RX-only Data {len(image)} bytes {len(pages)} framed pages')
    print(f'SHA256 {EXPECTED_SHA}')
    print('Backups: factory MCU/NOR plus post-Flux installed KUL2; calibration protected')
    print('Only 0x110000..0x190000 NOR writes enabled; TX locked; Data FSK RX only')
    if args.port!=PORT or os.path.realpath(args.port)!=DEVICE:
        raise SystemExit('refusing unknown AIOC identity/device')
    if not args.flash:
        print('DRY RUN: no serial commands transmitted')
        return
    if not args.accept_fd6818_rx_only_data:
        raise SystemExit('explicit conversion flag required')
    s=serial.Serial(port=None,baudrate=115200,timeout=.04,write_timeout=2,
                    exclusive=True,rtscts=False,dsrdtr=False)
    s.dtr=False;s.rts=False;s.port=args.port
    with s:
        if args.serial_update:
            # Active Flux must positively identify the connected original K6
            # before this script issues ANY reboot or bootloader frame.
            cable=Cable(s,log=lambda *_args,**_kwargs:None)
            if not cable.handshake(CABLE_HANDSHAKE,wait=4):
                raise RuntimeError('no running Flux cable session; serial UPDATE refused')
            ident=cable.info()
            cap=cable.capabilities()
            if ident.get('protocol')!=5 or ident.get('slots')!=32:
                raise RuntimeError('unexpected original K6 serial identity; no reboot sent')
            if cap.get('module_api_max')!=23 or cap.get('fsk_rx') or not cap.get('scanner') or not cap.get('designer'):
                raise RuntimeError('unexpected current radio capabilities; no reboot sent')
            print('RUNNING Flux protocol/API23/Scanner/Designer confirmed; sending cable END reboot, catching bootloader window',flush=True)
            cable.call(CMD_END)
            time.sleep(.03)
            if not catch_window(s,2.0,trace=lambda msg: print(msg,flush=True)):
                raise RuntimeError('UPDATE window missed; no firmware pages sent; retry serial-update')
            print('STOCK BOOTLOADER UPDATE caught over serial',flush=True)
        # The transfer function refuses unexpected running-firmware telemetry
        # even when the bootloader has been caught via the 0x42 handshake.
        output=transfer(s,pages,after_seconds=6,bootloader_authenticated=args.serial_update)
    LOG_DIR.mkdir(mode=0o700,exist_ok=True)
    os.chmod(LOG_DIR,0o700)
    (LOG_DIR/'post-end.bin').write_bytes(output)
    os.chmod(LOG_DIR/'post-end.bin',0o600)
    booted=b'K6 LCD hook registered' in output
    converted=b'KUL2 format result=0' in output
    opened=b'KUL2 open=0' in output
    recovery=b'KUL2 recovery needed' in output
    result={'image_sha256':EXPECTED_SHA,'bytes':len(image),'page_acks':len(pages),
            'boot_banner_detected':booted,'kul2_new_directory_reported':converted,
            'kul2_existing_directory_reported':opened,'recovery_needed_reported':recovery,
            'post_end_uart_bytes':len(output),'physical_screen_verified':False,
            'physical_nor_readback_verified':False,
            'write_allowed_start':'0x110000','write_allowed_end_exclusive':'0x190000',
            'tx_allowed':False,'data_rx_enabled':True,'data_tx_enabled':False,'port':PORT}
    (LOG_DIR/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    print('POST-END',repr(output[:650]),flush=True)
    print('RECEIPT',json.dumps(result,indent=2),flush=True)
    if not booted or not opened:
        raise RuntimeError('ACKed application transfer but existing KUL2 directory not positively confirmed')

if __name__=='__main__':main()
