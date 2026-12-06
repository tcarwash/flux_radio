#!/usr/bin/env python3
"""OFFLINE: boot linked API30 K6, install real Sotto GP0 code, enter it and trace startup.

This smoke gate does not model DMA or exercise speech. It deliberately runs
until the firmware-owned GP0 producer is enabled; a subsequent test must
provide PDM and prove a complete RF/codec session. No hardware access.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR
from modem import k6mod
from sim.k6emu.rf.virtual_link import Channel,VirtualAir,VirtualTxBackend
from tools.k6_sotto_rx4800_dispatch_gate import Dispatcher, ENTRY, STOP
from tools.k6_sotto_module import build
from tools.k6_sotto_virtual_link import prepare
from tools.k6_sotto_opt_bench import mixed_pcm
from tools.k6_user_store_migrate import BASE,END,compact
from tools.k6_fsk_virtual_link import HZ


def run(elf:Path,image:Path,tree:Path,max_quanta=70000,source_halves:int=0,
        library_layout:str='legacy'):
    with tempfile.TemporaryDirectory(prefix='sotto-voice-boot-smoke-') as path:
        artifacts=prepare(tree,Path(path),pcm=mixed_pcm())
        code,entry=build(True,gp0_irq_tx=True,ram_micro=True,gp0_pga_code=0)
        deck=k6mod.image(artifacts['deck'],0,serial=77,key=None,level=31,lib=14,cards=True)
        packed,manifest=compact({14:deck})
        # Compiled C's kl_locate must agree with the selected virtual NOR
        # layout, otherwise a legacy image can misleadingly load an old slot.
        disasm=subprocess.check_output(['llvm-objdump','-d',str(elf)],text=True)
        locator=disasm.split('<kl_locate>:',1)
        if len(locator)!=2:raise RuntimeError('Missing linked C module library locator')
        locator=locator[1].split('\n\n',1)[0]
        packed_linked='<ku_open>' in locator and '<ku_lookup>' in locator
        if packed_linked!=(library_layout=='packed'):
            raise RuntimeError('Requested library fixture does not match compiled KUL2 locator')
        legacy_deck=BASE+14*0x4000
        overrides=({0x100000:artifacts['cb'],BASE:packed} if packed_linked else
                   {0x100000:artifacts['cb'],legacy_deck:deck})
        fw=Dispatcher(elf,image,artifacts['names'],require_rx=False,
                      flash_overrides=overrides,
                      boot_instructions=18_000_000 if packed_linked else 6_000_000)
        b=fw.board
        try:
            # The real KD32 remaps SRAM at 0 when txdog owns the vector table.
            # Mirror CPU writes into Unicorn's address-zero vector alias as in
            # the independently qualified service gate. Do not alter firmware.
            def mirror(uc,access,addr,size,value,user):
                if (b.regs.get(0x40010000,2)&3)==3 and b.memory_alias_mapped:
                    offset=addr-0x20000000
                    if 0<=offset and offset+size<=0x1000:
                        uc.mem_write(offset,value.to_bytes(size,'little'))
            b.uc.hook_add(UC_HOOK_MEM_WRITE,mirror,
                          begin=0x20000000,end=0x20000fff)
            nm=subprocess.check_output(['llvm-nm','--demangle',str(elf)],text=True)
            addrs=[int(f[0],16) for l in nm.splitlines() if (f:=l.split(maxsplit=2)) and len(f)==3 and f[2].startswith('aura::ui::mod_flush::')]
            assert len(addrs)==1,addrs
            b.uc.hook_add(UC_HOOK_CODE,lambda uc,a,s,u:(uc.reg_write(UC_ARM_REG_R0,0),uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR)|1)),begin=addrs[0],end=addrs[0])
            from unicorn.arm_const import UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
            resource_trace=[]
            resource_counts={}
            mic_return_hooks=set()
            for symbol in ('aura::app::pager::mod_fd_read',
                           'aura::app::pager::mod_sotto_resource_open',
                           'aura::app::pager::mod_sotto_resource_read', 'kl_locate', 'aura::app::pager::mod_sotto_mic_stream', 'aura::app::pager::mod_lcd_text'):
                add=[int(f[0],16) for l in nm.splitlines() if (f:=l.split(maxsplit=2)) and len(f)==3 and f[2]==symbol]
                assert len(add)==1,(symbol,add)
                def on_resource(uc,addr,size,user,symbol=symbol):
                    name=symbol.split('::')[-1]
                    resource_counts[name]=resource_counts.get(name,0)+1
                    if name=='mod_sotto_resource_read':
                        buf=uc.reg_read(UC_ARM_REG_R2)
                        nbytes=uc.reg_read(UC_ARM_REG_R3)
                        ret=uc.reg_read(UC_ARM_REG_LR)&~1
                        if nbytes<=256 and len(resource_trace)<230:
                            def on_read_return(uc,a,size,user,buf=buf,nbytes=nbytes):
                                val=uc.reg_read(UC_ARM_REG_R0)
                                resource_trace.append(('resource_return',val if val<0x80000000 else val-0x100000000,
                                    bytes(uc.mem_read(buf,min(nbytes,32))).hex(),
                                    bytes(b.flash_data[0x100000:0x100020]).hex()))
                            uc.hook_add(UC_HOOK_CODE,on_read_return,begin=ret,end=ret)
                    if name=='mod_lcd_text':
                        textptr=uc.reg_read(UC_ARM_REG_R1)
                        try: resource_trace.append(('lcd_text',uc.mem_read(textptr,80).split(b'\0')[0].decode(errors='replace')))
                        except Exception as exc:resource_trace.append(('lcd_text_invalid',repr(exc)))
                    if name=='mod_sotto_mic_stream':
                        op=uc.reg_read(UC_ARM_REG_R0)
                        if op==8:
                            def reg32(addr):
                                return int.from_bytes(uc.mem_read(addr,4),'little')
                            resource_trace.append(('gp0_start_preflight',{
                                'r1_ptr':uc.reg_read(UC_ARM_REG_R1),'r2_fs':uc.reg_read(UC_ARM_REG_R2),
                                'rcc_ahb':reg32(0x40021014),'rcc_apb2':reg32(0x40021018),
                                'dma_isr':reg32(0x40020000),'dma_ccr':reg32(0x40020008),
                                'dma_cndtr':reg32(0x4002000c),'dma_cpar':reg32(0x40020010),
                                'dma_cmar':reg32(0x40020014),
                                'nvic_iser':reg32(0xe000e100),'nvic_ispr':reg32(0xe000e200),
                                'sram_vector':reg32(0x20000064),
                                'module_arena_end':fw.syms['arena']+fw.arena_bytes,
                            }))
                        ret=uc.reg_read(UC_ARM_REG_LR)&~1
                        if op!=3 or resource_counts[name]<=4:
                            resource_trace.append(('mic_start',op,ret))
                        if (ret,op) not in mic_return_hooks:
                            mic_return_hooks.add((ret,op))
                            def on_mic_result(uc,a,size,user,op=op):
                                v=uc.reg_read(UC_ARM_REG_R0)
                                if (op!=3 or len(resource_trace)<250):
                                    resource_trace.append(('mic_end',op,v if v<0x80000000 else v-0x100000000))
                            uc.hook_add(UC_HOOK_CODE,on_mic_result,begin=ret,end=ret)
                    if name=='kl_locate':
                        addr=uc.reg_read(UC_ARM_REG_LR)&~1
                        if not hasattr(fw,'loc_return_addrs'):fw.loc_return_addrs=set()
                        if addr not in fw.loc_return_addrs:
                            fw.loc_return_addrs.add(addr)
                            def on_return(uc,a,size,user):
                                if len(resource_trace)<250:resource_trace.append(('kl_locate_result',uc.reg_read(UC_ARM_REG_R0)))
                            uc.hook_add(UC_HOOK_CODE,on_return,begin=addr,end=addr)
                    n=resource_counts[name]
                    if (n<=8 or n%60==0) and len(resource_trace)<250:
                        resource_trace.append((name,n,*[uc.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]))
                b.uc.hook_add(UC_HOOK_CODE,on_resource,begin=add[0],end=add[0])
            from tools.k6_user_store_migrate import locations
            if packed_linked:
                from tools.k6_user_store_migrate import locations
                addr,n=locations(bytes(b.flash_data[BASE:END]))[14]
                assert n==len(deck) and b.flash_data[BASE+addr:BASE+addr+n]==deck
                assert b.flash_data[legacy_deck:legacy_deck+4]!=b'K6M'
            else:
                assert b.flash_data[legacy_deck:legacy_deck+len(deck)]==deck
            n,envelope=fw.verified_cable_stage(code,entry,max_call_quanta=4000)
            b.set_gpio('A',10,0)
            air=VirtualAir(Channel())
            b.rf_backend=VirtualTxBackend(air,240_000,HZ)
            names={'pcm':'SOTTO_GP0_PCM_RING','raw':'SOTTO_GP0_RAW_RING','irq':'sotto_gp0_dma_irq','err':'SOTTO_GP0_ERROR'}
            sym={}
            names['seen']='SOTTO_GP0_IRQ_COUNT'
            names['error']='SOTTO_GP0_ERROR'
            for l in nm.splitlines():
                f=l.split(maxsplit=2)
                if len(f)==3 and f[2] in names.values():sym[f[2]]=int(f[0],16)
            assert len(sym)==len(set(names.values())),sym
            fw.returned=False
            from unicorn.arm_const import UC_ARM_REG_R1,UC_ARM_REG_SP
            for reg,value in ((UC_ARM_REG_R0,fw.syms['app']),
                         (UC_ARM_REG_R1,0x20005800),(UC_ARM_REG_SP,0x20005fe0),
                         (UC_ARM_REG_LR,STOP|1),(UC_ARM_REG_PC,fw.linked[ENTRY]|1)):
                b.uc.reg_write(reg,value)
            enabled=False
            for quantum in range(max_quanta):
                b.run(2048,1024)
                if b.fault or fw.returned:break
                ptr=int.from_bytes(b.uc.mem_read(sym[names['pcm']],4),'little')
                if ptr:
                    enabled=True
                    break
            # Optional joined producer/consumer test: real linked GP0 IRQ,
            # invoked between real ARM foreground quanta. This cannot model
            # physical DMA bus stalls, exception latency or actual on-air RF.
            joined={}
            if enabled and source_halves:
                if source_halves<1 or source_halves>512:
                    raise ValueError('Offline PDM fixture supports 1..512 halves')
                from tools.k6_sotto_voice_continuous_arm_gate import fixture_groups
                import numpy as np
                from tools.k6_gp0_noise_filter_model import compile_variants,run as rust_replay
                from tools.k6_sotto_virtual_link import decode_session
                from tools.k6_fsk_emulator_replay import receive
                from sim.k6emu.rf.backend import RFBackend
                from sim.k6emu.rf.virtual_link import AirSource
                import ctypes as C
                groups=fixture_groups()
                tramp=0x20010000
                b.uc.mem_map(tramp,4096)
                b.uc.mem_write(tramp,b'\x70\x47')
                complete=[False]
                def irq_return(uc,addr,size,user):
                    complete[0]=True
                    uc.emu_stop()
                b.uc.hook_add(UC_HOOK_CODE,irq_return,begin=tramp,end=tramp)
                raw=int.from_bytes(b.uc.mem_read(sym[names['raw']],4),'little')
                assert raw!=0
                half_period=96_000_000*8/87260
                next_half=b.cycles+half_period
                consumed_max=0;depth_max=0;produced_max=0
                half=0;irq_insns=0;released=False
                for quantum in range(max_quanta):
                    b.run(1024,256)
                    if b.fault or fw.returned:break
                    pcm_ptr=int.from_bytes(b.uc.mem_read(sym[names['pcm']],4),'little')
                    if pcm_ptr:
                        produced,consumed,offset,lost=b.uc.mem_read(pcm_ptr+640,4)
                        consumed_max=max(consumed_max,consumed)
                        produced_max=max(produced_max,produced)
                        depth_max=max(depth_max,(produced-consumed)&255)
                        if lost:break
                    if half<source_halves and not released and pcm_ptr:
                        while b.cycles>=next_half and half<source_halves:
                            payload=bytearray(512)
                            for group in range(8):
                                g=half*8+group
                                pop=groups[g]
                                for i in range(64):
                                    payload[group*64+i]=2 if (i*17+g*11)%64<pop else 0
                            b.uc.mem_write(raw+(half%2)*512,bytes(payload))
                            b.regs[0x40020000]=4 if half%2==0 else 2
                            b.regs[0x40014824]=0
                            saved=b.uc.context_save()
                            try:
                                b.uc.reg_write(UC_ARM_REG_SP,0x20005e00)
                                b.uc.reg_write(UC_ARM_REG_LR,tramp|1)
                                b.uc.reg_write(UC_ARM_REG_PC,sym[names['irq']]|1)
                                complete[0]=False
                                for _ in range(160):
                                    b.run(256,256)
                                    irq_insns+=256
                                    if complete[0] or b.fault:break
                                if b.fault or not complete[0]:
                                    raise RuntimeError(f'Linked ARM GP0 IRQ did not return: {b.fault}')
                            finally:b.uc.context_restore(saved)
                            half+=1
                            next_half+=half_period
                    if half>=source_halves and not released:
                        b.set_gpio('A',10,1)
                        released=True
                interrupts=int.from_bytes(b.uc.mem_read(sym[names['seen']],4),'little')
                error=int.from_bytes(b.uc.mem_read(sym[names['error']],4),'little')
                end_pcm=int.from_bytes(b.uc.mem_read(sym[names['pcm']],4),'little')
                end_raw=int.from_bytes(b.uc.mem_read(sym[names['raw']],4),'little')
                joined=dict(source_halves=half,interrupts_seen=interrupts,
                    released=released,module_return=fw.module_ret,returned=fw.returned,
                    fault=str(b.fault),produced_max=produced_max,consumed_max=consumed_max,
                    max_depth=depth_max,irq_instruction_budget=irq_insns,
                    dma_error=error,ring_cleared=end_pcm==0,raw_cleared=end_raw==0,
                    completed_bursts=len(air.bursts),rf_status=b.rf_backend.tx_status(),
                    uart_tail=bytes(b.uart_tx[-600:]).decode(errors='replace'))
                if not (half==source_halves and interrupts==half and error==0
                        and produced_max==consumed_max and depth_max<=3
                        and end_pcm==0 and end_raw==0 and fw.returned
                        and fw.module_ret and fw.module_ret[0]>0
                        and not b.fault and not b.rf_backend.tx_status()['active']):
                    raise RuntimeError(f'Joined GP0 producer / codec gate failed: {joined}')
                if source_halves==512:
                    if len(air.bursts)<3:raise RuntimeError('Missing FDV1 virtual RF bursts')
                    rx=RFBackend(AirSource(air,240000,air.bursts[0].hz))
                    try:
                        frames,rf_rx=receive(rx,tune=air.bursts[0].hz,
                            duration=air.bursts[-1].end+.2,frame_bytes=66,
                            threshold=4,poll_us=500)
                    finally:rx.close()
                    codec,session=decode_session(frames)
                    with tempfile.TemporaryDirectory(prefix='sotto-joined-rust-') as path2:
                        executable=compile_variants(Path(path2))['legacy']
                        pcm=rust_replay(executable,np.frombuffer(groups,dtype=np.uint8))
                    if len(pcm)!=352:raise RuntimeError('Unexpected Rust reference PCM size')
                    native=C.CDLL(str(Path(path)/'ref.so'))
                    native.slim_enc_bytes.restype=C.c_uint
                    native.slim_enc_init.argtypes=[C.c_void_p]
                    native.slim_encode10.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p]
                    native.slim_flush.argtypes=[C.c_void_p,C.c_void_p]
                    state=C.create_string_buffer(native.slim_enc_bytes()); native.slim_enc_init(state)
                    samples=list(pcm)+[0]*((-len(pcm))%80)
                    block=(C.c_int16*80)(); out=C.create_string_buffer(6);truth=bytearray()
                    for i in range(0,len(samples),80):
                        for j,v in enumerate(samples[i:i+80]):block[j]=int(v)
                        if native.slim_encode10(state,block,out):truth.extend(out.raw)
                    for _ in range(4):
                        if not native.slim_flush(state,out):break
                        truth.extend(out.raw)
                    else:raise RuntimeError('Sotto native codec exceeded 4 flush calls')
                    joined['independent_fsk_frames']=len(frames)
                    joined['fdv1_session']=session
                    joined['rust_reference_pcm_samples']=len(pcm)
                    joined['codec_bytes_received']=len(codec)
                    joined['native_codec_oracle_bytes']=len(truth)
                    joined['codec_exact_vs_native_reference']=codec==bytes(truth)
                    joined['received_codec_hex']=codec.hex()
                    joined['native_codec_reference_hex']=bytes(truth).hex()
                    joined['virtual_rf_fsk_rx']=rf_rx.get('fsk')
                    if not session['complete'] or codec!=bytes(truth):
                        raise RuntimeError(f'Joined virtual RF codec did not validate: {joined}')
            result={'reached_gp0_dma_start':enabled,'quanta':quantum,'fault':str(b.fault),
                    'module_return':fw.module_ret, 'trace':fw.trace,
                    'uart_tail':bytes(b.uart_tx[-800:]).decode(errors='replace'),
                    'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
                    'module_sha256':hashlib.sha256(code).hexdigest(),
                    'module_size':len(code),'arena_size':fw.arena_bytes, 'resource_trace':resource_trace, 'resource_counts':resource_counts, 'codebook_header':artifacts['cb'][:32].hex(), 'deck_len':len(artifacts['deck']),
                    'firmware_gp0_pcm_pointer':ptr,'rf_status':b.rf_backend.tx_status(), 'joined':joined,
                    'library_layout_used':library_layout, 'KUL2_library_supported':packed_linked,
                    'safe_for_hardware_flash':False, 'physical_transmission_tested':False}
            if not enabled:raise RuntimeError(json.dumps(result))
            return result
        finally:fw.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--elf',type=Path,required=True);p.add_argument('--image',type=Path,required=True);p.add_argument('--tree',type=Path,default=Path('.'));p.add_argument('--quanta',type=int,default=70000);p.add_argument('--halves',type=int,default=0);p.add_argument('--library-layout',choices=('legacy','packed'),default='legacy');p.add_argument('--report',type=Path)
    a=p.parse_args();r=run(a.elf,a.image,a.tree,a.quanta,a.halves,a.library_layout)
    if a.report:a.report.write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2))
