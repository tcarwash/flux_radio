#!/usr/bin/env python3
"""Linked ARM K6 continuous GP0 PCM producer with bounded foreground drains.

OFFLINE ONLY. Runs the actual firmware's compiled Cortex-M0 GP0 ISR as
linked in the selected MCU image, then mimics only the module foreground's
80-sample PCM dequeue. It does NOT implement physical DMA timings, bus
waits, firmware main-loop scheduling, FSK TX or Sotto codec. The positive
path validates complete decoded PCM against the ACTUAL extracted Rust
decimator and the required 7500/87260 fractional clock.

A separate negative test with no foreground drain must trip the existing
four-block queue overflow guard and disable DMA, rather than clobber memory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import sys

import numpy as np
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC,
    UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.k6_gp0_popcount_arm_gate import (
    symbols,FLASH_BASE,FLASH_MAP,SRAM_MAP,DMA_MAP,TIM_MAP,
    DMA_ISR,DMA_IFCR,DMA_CCR1,TIM17_CNT,RETURN,STACK,RAW,PCM,STATE_MODULE)
from tools.k6_gp0_noise_filter_model import compile_variants,run as rust_replay
from tools.k6_sotto_large_arena_preflash_gate import MAIN_STACK_FLOOR,RAM0_FREE_FLOOR
from tools.k6_ram0_audit import audit

FS=87260
PDM_GROUPS=4096
HALVES=PDM_GROUPS//8
RING_BYTES=644
PCM_WORDS=320

def read32(uc,addr):
    return struct.unpack('<I',uc.mem_read(addr,4))[0]

def write32(uc,addr,val):
    uc.mem_write(addr,struct.pack('<I',val))

def fixture_groups():
    # 320Hz + 870Hz two-formant toy waveform + silence.
    # This is deterministic synthetic PDM, not real human speech.
    seq=[]
    import math
    for i in range(PDM_GROUPS):
        sig=5*math.sin(2*math.pi*320*i/FS)+            2*math.sin(2*math.pi*870*i/FS)
        if i<128 or i>=3600:sig=0
        seq.append(max(0,min(64,32+round(sig))))
    return bytes(seq)

def validate_link(elf:Path,image:Path):
    if not (elf.is_file() and image.is_file()):raise FileNotFoundError('Missing ELF or MCU image')
    with tempfile.TemporaryDirectory(prefix='sotto-voice-arm-image-') as temp:
        copied=Path(temp)/'linked.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(copied)],
                      check=True,capture_output=True,timeout=20)
        data=image.read_bytes()
        if data!=copied.read_bytes():
            raise RuntimeError('ARM image does not match linked ELF')
    mem=audit(str(elf),mode='1')
    if not (mem['arena_bytes']==14976 and
            mem['stack_reservation']>=MAIN_STACK_FLOOR and
            mem['ram0_free']>=RAM0_FREE_FLOOR):
        raise RuntimeError('Unqualified MCU RAM0, stack or module arena layout')
    # Compact catalog-only firmware can be ~75KiB; RAM/link/symbol gates still apply.
    if not (70000<=len(data)<=122880):
        raise RuntimeError('Unexpected lean voice-lab firmware image size')
    s=symbols(elf)
    for line in subprocess.check_output(['llvm-nm','-S','--demangle',str(elf)],
                                        text=True,timeout=20).splitlines():
        parts=line.split(maxsplit=3)
        if len(parts)==4 and parts[3]=='SOTTO_GP0_ERROR':
            if 'SOTTO_GP0_ERROR' in s:
                raise RuntimeError('Duplicate linked GP0 error counter')
            s['SOTTO_GP0_ERROR']=(int(parts[0],16),int(parts[1],16))
    if s.get('SOTTO_GP0_ERROR') is None:
        raise RuntimeError('No linked GP0 fail-closed status symbol')
    return data,mem,s


def execute(elf:Path,image:Path,*,foreground:bool):
    image_bytes,layout,syms=validate_link(elf,image)
    sy=lambda k:syms[k][0]
    uc=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    uc.ctl_set_cpu_model(__import__('unicorn').arm_const.UC_CPU_ARM_CORTEX_M0)
    uc.mem_map(FLASH_MAP,0x40000)
    uc.mem_map(SRAM_MAP,0x20000)
    uc.mem_map(DMA_MAP,0x1000)
    uc.mem_map(TIM_MAP,0x1000)
    uc.mem_write(FLASH_BASE,image_bytes)
    uc.mem_write(RETURN,b'\x70\x47') # bx lr; hook intercepts
    uc.mem_write(sy(STATE_MODULE),b'\x01\x00\x00\x00')
    write32(uc,sy(STATE_MODULE)+16,FS)
    write32(uc,sy('SOTTO_GP0_PCM_RING'),PCM)
    write32(uc,sy('SOTTO_GP0_RAW_RING'),RAW)
    write32(uc,DMA_CCR1,0x30af)
    write32(uc,TIM17_CNT,0)

    instr=[0]
    def on_instruction(uc,pc,size,user):
        if pc==RETURN:
            uc.emu_stop()
            return
        instr[0]+=1
        if instr[0]>40000:raise RuntimeError('Linked GP0 ISR exceeded 40000 Thumb instructions')
    uc.hook_add(UC_HOOK_CODE,on_instruction)
    groups=fixture_groups()
    expected=[]
    depth_max=0
    seen_halves=0
    fault_at=None
    arm_irq=sy('sotto_gp0_dma_irq')
    max_insns=0
    produced_at_end=0
    consumed_at_end=0

    for j in range(HALVES):
        half=bytearray(512)
        for group in range(8):
            g=j*8+group
            pop=groups[g]
            for i in range(64):
                half[group*64+i]=2 if (i*17+g*11)%64<pop else 0
        uc.mem_write(RAW+(j%2)*512,bytes(half))
        write32(uc,DMA_ISR,4 if j%2==0 else 2)
        write32(uc,TIM17_CNT,0)
        for reg,value in ((UC_ARM_REG_SP,STACK),(UC_ARM_REG_LR,RETURN|1),
                           (UC_ARM_REG_PC,arm_irq|1),(UC_ARM_REG_R0,0),
                           (UC_ARM_REG_R1,0),(UC_ARM_REG_R2,0),(UC_ARM_REG_R3,0)):
            uc.reg_write(reg,value)
        instr[0]=0
        uc.emu_start(arm_irq|1,0,count=40000)
        max_insns=max(max_insns,instr[0])
        seen_halves=read32(uc,sy('SOTTO_GP0_IRQ_COUNT'))
        h,t,off,lost=uc.mem_read(PCM+640,4)
        produced_at_end,consumed_at_end=h,t
        depth_max=max(depth_max,(h-t)&255)
        err=read32(uc,sy('SOTTO_GP0_ERROR'))
        if err or lost or seen_halves!=j+1:
            fault_at=j
            if foreground:
                raise RuntimeError(f'Unexpected firmware GP0 IRQ overflow/error at half {j}: '
                                   f'ISR={seen_halves} produced={h} consumed={t} '
                                   f'off={off} lost={lost} err={err}')
            if not (err==3 and lost==1 and not(read32(uc,DMA_CCR1)&1)):
                raise RuntimeError(f'Overflow did not fail closed: half={j}, err={err}, lost={lost}')
            break
        if foreground:
            # Consume completed 80-sample blocks, in original queue order.
            # The REAL firmware ISR produces and maintains these counters;
            # the harness only models a prompt Sotto foreground dequeue.
            while t!=h:
                src=PCM+(t&3)*80*2
                block=np.frombuffer(bytes(uc.mem_read(src,160)),dtype='<i2')
                expected.extend(int(x) for x in block)
                t=(t+1)&255
                uc.mem_write(PCM+641,bytes((t,)))
                consumed_at_end=t
    if foreground:
        if seen_halves!=HALVES:raise RuntimeError('Not all 512 DMA halves completed')
        h,t,off,lost=uc.mem_read(PCM+640,4)
        if lost or read32(uc,sy('SOTTO_GP0_ERROR')):
            raise RuntimeError('Detected queue loss after real ARM ISR run')
        src=PCM+(h&3)*80*2
        if off:
            block=np.frombuffer(bytes(uc.mem_read(src,off*2)),dtype='<i2')
            expected.extend(int(x) for x in block)
        with tempfile.TemporaryDirectory(prefix='k6-sotto-voice-real-rust-') as tmp:
            actual_executable=compile_variants(Path(tmp))['legacy']
            truth=rust_replay(actual_executable,np.frombuffer(groups,dtype=np.uint8))
        produced_pcm=np.array(expected,dtype=np.int16)
        if not np.array_equal(produced_pcm,truth):
            delta=int(np.count_nonzero(produced_pcm!=truth)) if len(produced_pcm)==len(truth) else None
            raise RuntimeError(f'Linked Cortex-M0 GP0 audio does not match real Rust decimator '
                               f'(linked={len(produced_pcm)}, host={len(truth)}, disagree={delta})')
        result={
            'status':'PASS','linked_ARM_ISR_executed':True,
            'source_is_synthetic_GPIO_PDM':True,
            'true_voice_or_physical_RF_tested':False,
            'includes_real_Sotto_codec_execution':False,
            'image_sha256':hashlib.sha256(image_bytes).hexdigest(),
            'image_bytes':len(image_bytes),'interrupt_halves':seen_halves,
            'source_popcounts':PDM_GROUPS,'complete_pcm_samples':len(produced_pcm),
            'PCM_samples_exact_vs_actual_compiled_Rust':True,
            'PCM_bytes_sha256':hashlib.sha256(produced_pcm.tobytes()).hexdigest(),
            'full_80sample_blocks_consumed':len(expected)//80,
            'PCM_partial_samples':off,
            'max_queued_80sample_blocks':depth_max,
            'PCM_lost':lost,'ISR_error':read32(uc,sy('SOTTO_GP0_ERROR')),
            'max_isr_instructions_not_cycles':max_insns,
            'main_stack_reservation_bytes':layout['stack_reservation'],
            'module_arena_bytes':layout['arena_bytes'],
            'protected_ram0_free_bytes':layout['ram0_free'],
            'foreground_is_mock_80sample_dequeue':True,
        }
    else:
        if fault_at is None:
            raise RuntimeError('Unconsumed PCM producer did not enforce four-block overflow')
        result={'status':'PASS','linked_ARM_ISR_executed':True,
                'unconsumed_foreground_intentionally_starved':True,
                'fail_closed_dma_stopped':True,
                'overflow_at_half':fault_at,
                'max_queued_80sample_blocks':depth_max,
                'ISR_error':read32(uc,sy('SOTTO_GP0_ERROR')),
                'source_is_synthetic_GPIO_PDM':True,
                'true_voice_or_physical_RF_tested':False}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--elf',required=True,type=Path)
    p.add_argument('--image',required=True,type=Path)
    p.add_argument('--mode',choices=('foreground','starved'),required=True)
    p.add_argument('--report',required=True,type=Path)
    args=p.parse_args()
    if args.report.exists():p.error('Refusing to overwrite evidence')
    result=execute(args.elf,args.image,foreground=args.mode=='foreground')
    with args.report.open('x') as f:json.dump(result,f,indent=2,sort_keys=True)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':main()
