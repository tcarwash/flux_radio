#!/usr/bin/env python3
"""Read-only fail-closed safety gate for large-arena K6 PGA12+AGC image.

Does not open serial, program SPI/MCU, key RF, or modify the radio. Actual
linked ELF and image must match. Image accepted for flash only if ALL
RAM/stack requirements and recovery snapshots pass; no bypass switch.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_build_identity import image_build_id
from k6_ram0_audit import audit
from k6_sotto_module import (build,SOTTO_ARENA_BYTES,SOTTO_SCRATCH_RESERVE,
  SOTTO_MODULE_OVERHEAD,SOTTO_LIVE_SCRATCH_REQUIRED,SOTTO_MICRO_SCRATCH_SAVED)

MAIN_STACK_FLOOR=4096
RAM0_FREE_FLOOR=256
MODULE_SCRATCH_FLOOR=48
MAX_FLASH=122880
EXPECTED_ROLLBACK_SHA='2f839cbefafac6fa590a0a49e7cb963ba6cef6883b446808cb091e575f295665'
EXPECTED_SPI_SHA='e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f'

def qualify(memory:dict,module_size:int,firmware_bytes:int)->dict:
    scratch=memory['arena_bytes']-SOTTO_SCRATCH_RESERVE-SOTTO_MODULE_OVERHEAD-module_size
    required=SOTTO_LIVE_SCRATCH_REQUIRED-SOTTO_MICRO_SCRATCH_SAVED
    margin=scratch-required
    failed=[]
    if firmware_bytes>MAX_FLASH:failed.append('MCU firmware flash budget exceeded')
    if memory['arena_bytes']!=14976 or SOTTO_ARENA_BYTES!=14976:
        failed.append('Missing exact 14976B live module arena')
    if margin<MODULE_SCRATCH_FLOOR:
        failed.append('Encoder and module scratch margin below 48B')
    if memory['stack_reservation']<MAIN_STACK_FLOOR:
        failed.append(f'Main stack reserve {memory["stack_reservation"]}B < {MAIN_STACK_FLOOR}B')
    if memory['ram0_free']<RAM0_FREE_FLOOR:
        failed.append(f'Protected RAM0 free {memory["ram0_free"]}B < {RAM0_FREE_FLOOR}B')
    return {'status':'PASS' if not failed else 'BLOCKED',
      'flash_authorized':False, # Even PASS still requires attended review.
      'physical_trial_authorized':False,
      'memory':memory,'image_bytes':firmware_bytes,
      'module_bytes':module_size,'sotto_pcm_scratch_available':scratch,
      'sotto_pcm_scratch_required':required,'sotto_pcm_scratch_headroom':margin,
      'minimum_main_stack_bytes':MAIN_STACK_FLOOR,
      'minimum_protected_ram0_free_bytes':RAM0_FREE_FLOOR,
      'failures':failed}

def run(image:Path,elf:Path,rollback:Path,spi:Path)->dict:
    for f in (image,elf,rollback,spi):
        if not f.is_file():raise FileNotFoundError(f)
    if hashlib.sha256(rollback.read_bytes()).hexdigest()!=EXPECTED_ROLLBACK_SHA:
        raise RuntimeError('Missing exact physically proven rollback image')
    if spi.stat().st_size!=2097152 or hashlib.sha256(spi.read_bytes()).hexdigest()!=EXPECTED_SPI_SHA:
        raise RuntimeError('Missing full verified radio SPI snapshot')
    with tempfile.TemporaryDirectory(prefix='k6-sotto-elf-match-') as td:
        extracted=Path(td)/'linked.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(extracted)],
          check=True,capture_output=True,timeout=25)
        if extracted.read_bytes()!=image.read_bytes():
            raise RuntimeError('Image differs from actual linked ARM ELF')
    mem=audit(str(elf),mode='1')
    opts=dict(host_resources=True,gp0_irq_tx=True,gp0_pga_code=12,gp0_agc=True,
              ram_micro=True,fast_div=True,fast_history_copy=True)
    module,_=build(**opts)
    result=qualify(mem,len(module),image.stat().st_size)
    result.update({'firmware_image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
      'firmware_build_id':image_build_id(image.read_bytes()),
      'module_sha256':hashlib.sha256(module).hexdigest(),
      'rollback_sha256':EXPECTED_ROLLBACK_SHA,
      'spi_sha256':EXPECTED_SPI_SHA,'read_only':True,
      'image_matches_elf':True,'rf_or_radio_hardware_touched':False})
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for item in ('image','elf','rollback','spi','report'):
        ap.add_argument('--'+item,type=Path,required=True)
    args=ap.parse_args()
    if args.report.exists():ap.error('Refusing to overwrite immutable qualification report')
    result=run(args.image,args.elf,args.rollback,args.spi)
    with args.report.open('x') as f:json.dump(result,f,indent=2,sort_keys=True)
    print(json.dumps(result,indent=2,sort_keys=True))
    if result['status']!='PASS':raise SystemExit(3)

if __name__=='__main__':main()
