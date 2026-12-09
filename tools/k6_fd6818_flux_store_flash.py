#!/usr/bin/env python3
"""First original-FD6818 Flux-KUL2 conversion deployment; dry-run default.

Only the orange K6 AIOC (2bbaa2ec). The application carries compiler-enforced
factory-NOR write limits: [0x110000,0x190000), no TX, no full flash erase.
First startup deliberately replaces stock voice bytes at the two KUL2 directory
sectors. MCU calibration/font sectors are outside the write allowlist.
"""
from __future__ import annotations
import argparse, hashlib, json, os, struct
from pathlib import Path
import serial
from k6_boot_paced import PORT, DEVICE, APP_BASE, frame
from k6_fd6818_bench_flash import check_backups
from k6_fd6818_full_flash import transfer
from flux_k6_fd6818_full import OUT, LIMIT
from k6_flash_policy import flash_bytes

CANDIDATE=OUT/'profiles/base-scan-designer'
IMAGE=CANDIDATE/'flux-fd6818.bin'
EXPECTED_SHA='8ad75ed37da6cbe96cb33bacad4c3ee0c347ba580bd8e15338d8da993591b020'
EXPECTED_BYTES=110_900
EXPECTED_PAGES=109
BACKUP_ROOT=Path.home()/'radio-backups/k6-orange-v022/firmware-full-20261208-1852'
LOG_DIR=BACKUP_ROOT/'flux-kul2-first-flash'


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
    needed={'target':'k6-fd6818','profile':'base-scan-designer',
            'module_api_level':23,'tx_allowed':False,'module_install_allowed':True,
            'external_nor_writes_allowed':True,'calibration_writes_allowed':False,
            'stock_formatting_allowed':False,'hardware_flash_allowed':False,
            'external_nor_write_range':['0x110000','0x190000']}
    for name, expected in needed.items():
        if receipt.get(name)!=expected:raise ValueError(f'unsafe KUL2 candidate policy {name}')
    if receipt.get('packs')!=['base','scan','designer']:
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
    a.add_argument('--accept-flux-kul2-conversion',action='store_true')
    a.add_argument('--port',default=PORT)
    args=a.parse_args()
    image,pages,receipt=prepare()
    print(f'Original FD6818 Flux-KUL2 {len(image)} bytes {len(pages)} framed pages')
    print(f'SHA256 {EXPECTED_SHA}')
    print('Backing data: 2 exact MCU passes and 2 exact NOR passes; calibration protected')
    print('Only 0x110000..0x190000 NOR writes enabled; TX locked; stock voice data there expendable')
    if args.port!=PORT or os.path.realpath(args.port)!=DEVICE:
        raise SystemExit('refusing unknown AIOC identity/device')
    if not args.flash:
        print('DRY RUN: no serial commands transmitted')
        return
    if not args.accept_flux_kul2_conversion:
        raise SystemExit('explicit conversion flag required')
    s=serial.Serial(port=None,baudrate=115200,timeout=.04,write_timeout=2,
                    exclusive=True,rtscts=False,dsrdtr=False)
    s.dtr=False;s.rts=False;s.port=args.port
    with s:
        # The transfer function refuses a running application before any write.
        output=transfer(s,pages,after_seconds=6)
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
            'tx_allowed':False,'port':PORT}
    (LOG_DIR/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    print('POST-END',repr(output[:650]),flush=True)
    print('RECEIPT',json.dumps(result,indent=2),flush=True)
    if not booted or not (converted or opened):
        raise RuntimeError('ACKed application transfer but full KUL2 startup not positively confirmed')

if __name__=='__main__':main()
