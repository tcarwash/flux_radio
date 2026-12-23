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
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP
from modem import k6mod
from sim.k6emu.rf.virtual_link import Channel,VirtualAir,VirtualTxBackend
from tools.k6_sotto_rx4800_dispatch_gate import Dispatcher, ENTRY, STOP
from tools.k6_sotto_module import build
from tools.k6_sotto_virtual_link import prepare
from tools.k6_sotto_opt_bench import mixed_pcm
from tools.k6_user_store_migrate import BASE,END,compact
from tools.k6_fsk_virtual_link import HZ


def classify_compiled_kul2_locator(disasm:str,*,source_c:Path)->str:
    """Distinguish bounded packed KUL2 calls and Clang's inlined equivalent.

    Inlining `ku_locate_ro` into `kl_locate` is legitimate for a full-feature
    C-LTO host: its source is still the bounded 128-byte-window implementation.
    A legacy `ku_open` + `ku_lookup` callback loads a >1KiB directory onto
    the 1,152B callback stack; *never* mark that unsafe path as qualified.
    Require the linked inline implementation to use its own CRC validator,
    correct KUL2 magic, and a bounded stack frame, in addition to the exact
    compiled source delegation. Dynamic callback-SP checks still follow.
    """
    import re
    pieces=disasm.split('<kl_locate>:',1)
    if len(pieces)!=2:raise RuntimeError('Missing linked C module library locator')
    body=pieces[1].split('\n\n',1)[0]
    if '<ku_locate_ro>' in body:
        return 'packed-ro-call'
    if '<ku_open>' in body or '<ku_lookup>' in body:
        raise RuntimeError('Unsafe legacy stacked KUL2 directory lookup in callback')
    magic='0x324c554b' in body
    crc='<k6_crc32>' in body
    if magic or crc:
        # The proven streaming lookup is the *only* C source the KUL2
        # callback can delegate to. Do not accept new implementations based
        # on matching a magic value alone.
        source=source_c.read_text()
        expected='return ku_locate_ro(fl,(unsigned)slot,addr,len);'
        frames=[int(n,16) for n in re.findall(r'\bsub\s+sp,\s+#0x([0-9a-f]+)',body)]
        if (source.count(expected)!=1 or not (magic and crc)
            or not frames or max(frames)>512):
            raise RuntimeError('Inlined KUL2 lookup not bounded and source-verified')
        return 'packed-ro-inline'
    return 'fixed-slot'


def qualify_packed_callback_stack(observation:dict,*,minimum_margin:int=256,
                                  locator_mode:str='packed-ro-call')->int:
    """Fail closed if the real KUL2 lookup did not execute safely on its host stack.

    Function-level SP readings are sampled from linked ARM instructions after
    Unicorn translation-cache invalidation. This does not prove every possible
    ISR, handler, library operation, or physical interrupt interleaving.
    """
    if not observation.get('post_boot_tb_invalidated'):
        raise RuntimeError('ARM KUL2 stack probe was not instrumented before dispatch')
    bottom=int(observation['callback_page_bottom'],16)
    calls=observation['calls']
    observed=observation['min_sp']
    if locator_mode=='packed-ro-inline':
        if observation.get('compiled_kul2_locator_mode')!='packed-ro-inline':
            raise RuntimeError('Inlined KUL2 source/linked CRC proof missing')
        required=('kl_locate','k6_crc32')
    elif locator_mode=='packed-ro-call':
        required=('kl_locate','ku_locate_ro','k6_crc32')
    else:
        raise RuntimeError('Unsupported KUL2 locator cannot pass callback stack audit')
    if any(calls.get(name,0)<1 or name not in observed for name in required):
        raise RuntimeError('KUL2 read-only lookup was not executed and observed')
    margin=min(observed[name] for name in required)-bottom
    observation['kul2_lookup_stack_margin_bytes']=margin
    observation['kul2_lookup_stack_floor_bytes']=minimum_margin
    observation['kul2_lookup_stack_pass']=margin>=minimum_margin
    if margin<minimum_margin:
        raise RuntimeError(f'KUL2 callback stack margin {margin} B is below {minimum_margin} B floor')
    return margin


MAX_SYNTHETIC_HALVES = 240_000  # 21.997 s at the nominal 87,260 group/s


def sustained_fixture_groups(halves:int,profile:str='repeated',group_rate:int=87260)->bytes:
    """Synthetic PDM popcounts (0..64), never claims actual microphone bits.

    `repeated` is the unchanged earlier oracle fixture. `staged` adds
    quiet/noisy/loud/transient segments, and is deterministically seeded.
    Input groups follow the nominal GP0 87,260 count/s clock, *not* a
    hardware-measured rate. No firmware behavior changes.
    """
    if not 1<=halves<=MAX_SYNTHETIC_HALVES:
        raise ValueError(f'Offline fixture supports 1..{MAX_SYNTHETIC_HALVES} halves')
    if not 80_000<=group_rate<=100_000:
        raise ValueError('Model GP0 group rate outside guarded 80-100k/s interval')
    from tools.k6_sotto_voice_continuous_arm_gate import fixture_groups
    n=halves*8
    if profile=='repeated':
        pattern=fixture_groups()
        return (pattern*((n+len(pattern)-1)//len(pattern)))[:n]
    if profile!='staged':
        raise ValueError('Unsupported GP0 synthetic PDM fixture profile')
    import numpy as np
    out=np.empty(n,dtype=np.uint8)
    edges=[n*i//5 for i in range(6)]
    # Explicit zero-signal / silence: the PDM popcount 32 baseline.
    out[edges[0]:edges[1]]=32
    # Quiet input: low-level 220/660 Hz model, no gain adjustments.
    t=np.arange(edges[1],edges[2],dtype=np.float64)/group_rate
    out[edges[1]:edges[2]]=np.clip(np.rint(32+2*np.sin(2*np.pi*220*t)+np.sin(2*np.pi*660*t)),0,64)
    # Seeded wideband count noise, representative of *hypotheses* only.
    rng=np.random.default_rng(0x5007706)
    out[edges[2]:edges[3]]=np.clip(np.rint(32+rng.normal(0,5,edges[3]-edges[2])),0,64)
    # Loud synthetic two-formant section, intentionally near count limits.
    t=np.arange(edges[3],edges[4],dtype=np.float64)/group_rate
    out[edges[3]:edges[4]]=np.clip(np.rint(32+19*np.sin(2*np.pi*320*t)+13*np.sin(2*np.pi*870*t)),0,64)
    # Mixed speech-like stimulus with small white-noise variation.
    t=np.arange(edges[4],edges[5],dtype=np.float64)/group_rate
    out[edges[4]:edges[5]]=np.clip(np.rint(32+7*np.sin(2*np.pi*450*t)+3*np.sin(2*np.pi*1300*t)+rng.normal(0,2,len(t))),0,64)
    return out.tobytes()


def gpio_payload_lut()->tuple[tuple[bytes,...],...]:
    """Accelerate fixture staging; same GPIO bit pattern as the old loop."""
    return tuple(tuple(bytes(2 if (i*17+phase)%64<pop else 0 for i in range(64))
                       for phase in range(64)) for pop in range(65))


def foreground_quantum(index:int,profile:str)->int:
    if profile=='steady':return 1024
    if profile=='jitter':
        # Vary call granularity while the linked ARM foreground/ISR and
        # virtual clock remain real. No busy-loop stubs or skip intervals.
        return (256,512,1024,2048,256,4096,512,1024)[index&7]
    raise ValueError('Unsupported foreground quantum profile')


def run(elf:Path,image:Path,tree:Path,max_quanta=70000,source_halves:int=0,
        library_layout:str='legacy',stack_probe:bool=False,
        fixture_profile:str='repeated',foreground_profile:str='steady',
        progress_every:int=0,input_group_rate:int=87260,auto_cap:bool=False,
        gp0_pga_code:int=0,source_raw:Path|None=None,
        source_provenance:Path|None=None):
    with tempfile.TemporaryDirectory(prefix='sotto-voice-boot-smoke-') as path:
        artifacts=prepare(tree,Path(path),pcm=mixed_pcm())
        if gp0_pga_code not in (0,12):
            raise ValueError('Joined voice research accepts baseline PGA0 or qualified PGA12 only')
        code,entry=build(True,gp0_irq_tx=True,ram_micro=True,gp0_pga_code=gp0_pga_code)
        deck=k6mod.image(artifacts['deck'],0,serial=77,key=None,level=31,lib=14,cards=True)
        packed,manifest=compact({14:deck})
        # No simulated library may be loaded through a guessed locator.
        # Clang can inline our small-stack KUL2 read-only lookup into its
        # full-feature caller; prove source+linked CRC+frame then SP-check it.
        disasm=subprocess.check_output(['llvm-objdump','-d',str(elf)],text=True)
        locator_mode=classify_compiled_kul2_locator(disasm,
                         source_c=Path(__file__).resolve().parents[1]/'c/k6/k6_lib.c')
        packed_linked=locator_mode in ('packed-ro-call','packed-ro-inline')
        if packed_linked!=(library_layout=='packed'):
            raise RuntimeError('Requested library fixture does not match compiled KUL2 locator')
        legacy_deck=BASE+14*0x4000
        overrides=({0x100000:artifacts['cb'],BASE:packed} if packed_linked else
                   {0x100000:artifacts['cb'],legacy_deck:deck})
        fw=Dispatcher(elf,image,artifacts['names'],require_rx=False,
                      flash_overrides=overrides,
                      # The pin-compatible normal-builder image takes longer to finish
                      # the boot-time NOR/catalog initialization than the
                      # isolated hand-linked v13 bench ELF. Running too soon
                      # makes read_bytes_checked return success with zeros.
                      boot_instructions=24_000_000 if packed_linked else 6_000_000)
        b=fw.board
        # Measured on this B-chip (Dec 5) before TX: REG18=0x4525.
        # Offline RFIC model only; never changes the user's radio.
        initial_reg18=0x4525 if gp0_pga_code==12 else b.fd_regs.get(0x18)
        if gp0_pga_code==12:b.fd_regs[0x18]=initial_reg18
        pga_trace=[]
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
            stack_observation={}
            if stack_probe:
                stack_observation={'entry_sp':{},'min_sp':{},'calls':{},
                                   'buffer_writes_below':[],'total_writes_below':0,
                                   'compiled_kul2_locator_mode':locator_mode}
                nm_sizes=subprocess.check_output(['llvm-nm','-S','--demangle',str(elf)],text=True)
                scope=('km_run_on_stack','km_call_host_stack','kl_locate',
                       'ku_open','ku_lookup','valid','k6_crc32',
                       'aura::app::pager::mod_sotto_resource_open',
                       'aura::app::pager::mod_sotto_resource_read')
                ranges={}
                for row in nm_sizes.splitlines():
                    fields=row.split(maxsplit=3)
                    if len(fields)==4 and fields[3] in scope:
                        ranges[fields[3]]=(int(fields[0],16),int(fields[1],16))
                # This optional symbol is absent from older images; its
                # absence is reported by the fail-closed qualification gate.
                for row in nm_sizes.splitlines():
                    fields=row.split(maxsplit=3)
                    if len(fields)==4 and fields[3]=='ku_locate_ro':
                        ranges['ku_locate_ro']=(int(fields[0],16),int(fields[1],16))
                        break
                for name in (*scope, *(['ku_locate_ro'] if 'ku_locate_ro' in ranges else [])):
                    if name not in ranges:raise RuntimeError('Stack probe symbol missing: '+name)
                    addr,nbytes=ranges[name]
                    def stack_scan(uc,pc,insn_size,unused,addr=addr,name=name):
                        sp=uc.reg_read(UC_ARM_REG_SP)
                        if pc==addr:
                            if len(stack_observation['entry_sp'].setdefault(name,[]))<5:
                                stack_observation['entry_sp'][name].append(hex(sp))
                            stack_observation['calls'][name]=stack_observation['calls'].get(name,0)+1
                        m=stack_observation['min_sp'].get(name,sp)
                        stack_observation['min_sp'][name]=min(m,sp)
                    b.uc.hook_add(UC_HOOK_CODE,stack_scan,begin=addr,end=addr+nbytes-1)
                # Diagnostic context only: below-buffer writes can also be
                # legitimate global/static writes, so DO NOT treat this count
                # as a stack-overflow signal. The SP minima above are gated.
                pg=[(int(a,16),int(n,16)) for a,n,typ,nm in
                    (row.split(maxsplit=3) for row in nm_sizes.splitlines()
                     if len(row.split(maxsplit=3))==4)
                    if nm=='aura::MODULE_PAGE_BUFFER_STORAGE']
                if len(pg)!=1:raise RuntimeError('Module page buffer not uniquely linked')
                page_bottom,page_size=pg[0]
                stack_observation['callback_page_bottom']=hex(page_bottom)
                stack_observation['callback_page_top']=hex(page_bottom+page_size)
                stack_observation['arena_base']=hex(fw.syms['arena'])
                def stack_writes(uc,access,address,size,value,unused):
                    # During ROM-resource operations, this region is reserved
                    # for the callback stack, not free application scratch.
                    if stack_observation['calls'].get('kl_locate',0):
                        if address<page_bottom:
                            stack_observation['total_writes_below']+=1
                            if len(stack_observation['buffer_writes_below'])<30:
                                stack_observation['buffer_writes_below'].append(
                                    (hex(address),size,hex(uc.reg_read(UC_ARM_REG_PC)),hex(uc.reg_read(UC_ARM_REG_SP))))
                b.uc.hook_add(UC_HOOK_MEM_WRITE,stack_writes,begin=0x20000e00,end=page_bottom-1)
                # The C library already ran in boot-time catalog scanning.
                # Unicorn caches translated ARM blocks; hooks added after boot
                # do not observe that previously translated code until the
                # affected translation blocks are explicitly invalidated.
                b.uc.ctl_remove_cache(0x08000000,0x08020000)
                stack_observation['post_boot_tb_invalidated']=True
            addrs=[int(f[0],16) for l in nm.splitlines() if (f:=l.split(maxsplit=2)) and len(f)==3 and f[2].startswith('aura::ui::mod_flush::')]
            assert len(addrs)==1,addrs
            b.uc.hook_add(UC_HOOK_CODE,lambda uc,a,s,u:(uc.reg_write(UC_ARM_REG_R0,0),uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR)|1)),begin=addrs[0],end=addrs[0])
            from unicorn.arm_const import UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
            resource_trace=[]
            resource_counts={}
            mic_return_hooks=set()
            # Trace PGA returns only after a fresh matching host call. ARM
            # code hooks persist at return PCs and otherwise misattribute
            # unrelated later callbacks to the original opcode.
            pga_pending_returns={}
            for symbol in ('aura::app::pager::mod_fd_read',
                           'aura::app::pager::mod_sotto_resource_open',
                           'aura::app::pager::mod_sotto_resource_read', 'kl_locate', 'aura::app::pager::mod_sotto_mic_stream', 'aura::app::pager::mod_lcd_text'):
                add=[int(f[0],16) for l in nm.splitlines() if (f:=l.split(maxsplit=2)) and len(f)==3 and f[2]==symbol]
                assert len(add)==1,(symbol,add)
                def on_resource(uc,addr,size,user,symbol=symbol):
                    name=symbol.split('::')[-1]
                    resource_counts[name]=resource_counts.get(name,0)+1
                    if name=='mod_sotto_resource_open':
                        slot=uc.reg_read(UC_ARM_REG_R0)
                        resource_trace.append(('resource_open_start_slot',slot,hex(uc.reg_read(UC_ARM_REG_SP))))
                        ret=uc.reg_read(UC_ARM_REG_LR)&~1
                        def resource_open_return(uc,a,size,user):
                            v=uc.reg_read(UC_ARM_REG_R0)
                            resource_trace.append(('resource_open_return',v if v<0x80000000 else v-0x100000000,
                                                   hex(uc.reg_read(UC_ARM_REG_SP))))
                        uc.hook_add(UC_HOOK_CODE,resource_open_return,begin=ret,end=ret)
                    if name=='mod_sotto_resource_read' and resource_counts[name]<=4:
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
                        if gp0_pga_code==12 and op in (1,7,11):
                            pga_pending_returns[ret]=op
                        if op!=3 or resource_counts[name]<=4:
                            resource_trace.append(('mic_start',op,ret))
                        if (ret,op) not in mic_return_hooks:
                            mic_return_hooks.add((ret,op))
                            def on_mic_result(uc,a,size,user,op=op):
                                v=uc.reg_read(UC_ARM_REG_R0)
                                if (gp0_pga_code==12 and op in (1,7,11)
                                    and pga_pending_returns.get(a)==op):
                                    del pga_pending_returns[a]
                                    pga_trace.append(dict(op=op,returned=v,
                                        reg18=b.fd_regs.get(0x18)))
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
            from unicorn.arm_const import UC_ARM_REG_R1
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
                if source_halves<1 or source_halves>MAX_SYNTHETIC_HALVES:
                    raise ValueError('Offline PDM fixture exceeds guarded synthetic limit')
                import numpy as np
                from tools.k6_gp0_noise_filter_model import compile_variants,run as rust_replay
                from tools.k6_sotto_virtual_link import decode_session
                from tools.k6_fsk_emulator_replay import receive
                from sim.k6emu.rf.backend import RFBackend
                from sim.k6emu.rf.virtual_link import AirSource
                import ctypes as C
                replay_meta=None
                if fixture_profile=='recorded-repeated':
                    if source_raw is None or source_provenance is None:
                        raise ValueError('Recorded RF replay requires both original-group file and provenance')
                    from tools.k6_sotto_voice_physical_fixture import repeated_verified_popcounts
                    groups,replay_meta=repeated_verified_popcounts(source_raw,source_provenance,source_halves)
                else:
                    if source_raw is not None or source_provenance is not None:
                        raise ValueError('Physical files require explicit recorded-repeated fixture mode')
                    groups=sustained_fixture_groups(source_halves,fixture_profile,input_group_rate)
                if auto_cap and not 19.99<=len(groups)/input_group_rate<=20.01:
                    raise ValueError('Automatic capture-cap test requires 20.0s modeled input')
                lut=gpio_payload_lut()
                started_at=time.monotonic()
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
                half_period=96_000_000*8/input_group_rate
                next_half=b.cycles+half_period
                consumed_max=0;depth_max=0;produced_max=0
                published_total=0;drained_total=0
                prev_head=0;prev_tail=0
                # Snapshot the PCM at the producer publication boundary, not
                # after Sotto may have consumed/overwritten its four-slot ring.
                captured_pcm=bytearray()
                pcm_publications=0
                partial_pcm=b''
                half=0;irq_insns=0;released=False
                for quantum in range(max_quanta):
                    q=foreground_quantum(quantum,foreground_profile)
                    b.run(q,min(q,256))
                    if b.fault or fw.returned:break
                    pcm_ptr=int.from_bytes(b.uc.mem_read(sym[names['pcm']],4),'little')
                    if pcm_ptr:
                        produced,consumed,offset,lost=b.uc.mem_read(pcm_ptr+640,4)
                        # Counters are eight-bit on-device; track modulo
                        # deltas to qualify full ring wrap as well as depth.
                        dh=(produced-prev_head)&255
                        dt=(consumed-prev_tail)&255
                        if dh>4 or dt>4:
                            raise RuntimeError('Unobserved large PCM counter jump')
                        published_total+=dh;drained_total+=dt
                        prev_head=produced;prev_tail=consumed
                        consumed_max=max(consumed_max,consumed)
                        produced_max=max(produced_max,produced)
                        depth_max=max(depth_max,(produced-consumed)&255)
                        if lost:break
                    if half<source_halves and not released and pcm_ptr:
                        while b.cycles>=next_half and half<source_halves:
                            pos=half*8
                            payload=b''.join(lut[groups[pos+group]][((pos+group)*11)&63]
                                             for group in range(8))
                            b.uc.mem_write(raw+(half%2)*512,payload)
                            b.regs[0x40020000]=4 if half%2==0 else 2
                            b.regs[0x40014824]=0
                            before_produced=b.uc.mem_read(pcm_ptr+640,1)[0]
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
                                after_produced,_,after_off,after_lost=b.uc.mem_read(pcm_ptr+640,4)
                                if (after_produced-before_produced)&255:
                                    if (after_produced-before_produced)&255!=1:
                                        raise RuntimeError('One GP0 ISR published multiple PCM blocks')
                                    captured_pcm.extend(b.uc.mem_read(
                                        pcm_ptr+(before_produced&3)*160,160))
                                    pcm_publications+=1
                                if half==source_halves-1 or (auto_cap and half>=source_halves-128):
                                    # For held-PTT auto-stop, the module can
                                    # close capture a few ISR halves before the
                                    # target. Preserve the last real partial
                                    # PCM block for the exact Rust oracle.
                                    partial_pcm=bytes(b.uc.mem_read(
                                        pcm_ptr+(after_produced&3)*160,after_off*2))
                            finally:b.uc.context_restore(saved)
                            half+=1
                            next_half+=half_period
                            if progress_every and half%progress_every==0:
                                print(f'GP0 ARM PROGRESS halves={half}/{source_halves} '
                                      f'cpu_s={(b.cycles/(96_000_000)):.3f} '
                                      f'wall_s={time.monotonic()-started_at:.1f}',
                                      file=sys.stderr,flush=True)
                    if half>=source_halves and not released and not auto_cap:
                        b.set_gpio('A',10,1)
                        released=True
                interrupts=int.from_bytes(b.uc.mem_read(sym[names['seen']],4),'little')
                error=int.from_bytes(b.uc.mem_read(sym[names['error']],4),'little')
                end_pcm=int.from_bytes(b.uc.mem_read(sym[names['pcm']],4),'little')
                end_raw=int.from_bytes(b.uc.mem_read(sym[names['raw']],4),'little')
                joined=dict(source_halves=half,interrupts_seen=interrupts,
                    released=released,module_return=fw.module_ret,returned=fw.returned,
                    fault=str(b.fault),produced_max=produced_max,consumed_max=consumed_max,
                    fixture_profile=fixture_profile,foreground_profile=foreground_profile,
                    measured_rf_replay=replay_meta,gp0_pga_code=gp0_pga_code,
                    pga_trace=pga_trace, modeled_gp0_group_rate=input_group_rate,
                    actual_synthetic_capture_seconds=round(half*8/input_group_rate,6),
                    auto_cap_holding_virtual_ptt=auto_cap,
                    physically_measured_gp0_rate=False,
                    wall_seconds=round(time.monotonic()-started_at,2),
                    published_total_observed=published_total,drained_total_observed=drained_total,
                    max_depth=depth_max,irq_instruction_budget=irq_insns,
                    dma_error=error,ring_cleared=end_pcm==0,raw_cleared=end_raw==0,
                    completed_bursts=len(air.bursts),rf_status=b.rf_backend.tx_status(),
                    uart_tail=bytes(b.uart_tx[-600:]).decode(errors='replace'))
                captured_to_target = half==source_halves
                if auto_cap:
                    captured_to_target = (source_halves-128<=half<=source_halves
                                          and half*8/input_group_rate>=19.98
                                          and not released)
                if gp0_pga_code==12:
                    expected_reg18=(initial_reg18&~0xf800)|(12<<11)
                    pga_ok=(not pga_pending_returns
                        and len(pga_trace)==3
                        and [x['op'] for x in pga_trace]==[11,7,1]
                        and any(x['op']==11 and x['returned']==0x4750 for x in pga_trace)
                        and any(x['op']==7 and x['returned']==0
                                and x['reg18']==expected_reg18 for x in pga_trace)
                        and any(x['op']==1 and x['returned']==0
                                and x['reg18']==initial_reg18 for x in pga_trace)
                        and b.fd_regs.get(0x18)==initial_reg18)
                    joined['pga12_exact_reg18_readback_and_restore']=pga_ok
                    if not pga_ok:
                        raise RuntimeError(f'Linked ARM PGA12 capability/apply/restore did not validate: {pga_trace}')
                if not (captured_to_target and interrupts==half and error==0
                        and 0<=published_total-drained_total<=4 and depth_max<=3
                        and end_pcm==0 and end_raw==0 and fw.returned
                        and fw.module_ret and fw.module_ret[0]>0
                        and not b.fault and not b.rf_backend.tx_status()['active']):
                    raise RuntimeError(f'Joined GP0 producer / codec gate failed: {joined}')
                if source_halves>=512:
                    if len(air.bursts)<3:raise RuntimeError('Missing FDV1 virtual RF bursts')
                    rx=RFBackend(AirSource(air,240000,air.bursts[0].hz))
                    try:
                        frames,rf_rx=receive(rx,tune=air.bursts[0].hz,
                            duration=air.bursts[-1].end+.2,frame_bytes=66,
                            threshold=4,poll_us=500,
                            scratch_bytes=16384 if source_halves>32768 else 4096)
                    finally:rx.close()
                    codec,session=decode_session(frames)
                    with tempfile.TemporaryDirectory(prefix='sotto-joined-rust-') as path2:
                        executable=compile_variants(Path(path2))['legacy']
                        pcm=rust_replay(executable,np.frombuffer(groups[:half*8],dtype=np.uint8))
                    if not 80<=len(pcm)<=200000:
                        raise RuntimeError('Unexpected Rust reference PCM size')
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
                    # Compare exact ARM interrupt-produced PCM (including final
                    # partial block before sl_pcm_close pads it) against the
                    # independently compiled firmware Rust decimator.
                    actual_pcm_bytes=bytes(captured_pcm)+partial_pcm
                    pcm_reference_bytes=pcm.astype('<i2').tobytes()
                    if len(actual_pcm_bytes)!=len(pcm_reference_bytes):
                        raise RuntimeError(f'ARM PCM capture has {len(actual_pcm_bytes)} bytes; '
                                           f'Rust reference {len(pcm_reference_bytes)}')
                    arm_pcm=np.frombuffer(actual_pcm_bytes,dtype='<i2')
                    disagree=np.nonzero(arm_pcm!=pcm)[0]
                    joined['synthetic_pcm_input_duration_seconds']=round(half*8/input_group_rate,6)
                    joined['arm_pcm_sample_count']=len(arm_pcm)
                    joined['arm_pcm_block_publications']=pcm_publications
                    # PCM emission is independent of uint8 queue counter wrap.
                    # Complete blocks published by the actual ISR must match
                    # Rust's exact output, even for >256 blocks.
                    if pcm_publications!=len(pcm)//80:
                        raise RuntimeError('Linked ISR PCM published-block count differs from Rust')
                    joined['arm_pcm_bytes_sha256']=hashlib.sha256(actual_pcm_bytes).hexdigest()
                    joined['rust_pcm_bytes_sha256']=hashlib.sha256(pcm_reference_bytes).hexdigest()
                    joined['arm_pcm_exact_vs_rust']=len(disagree)==0
                    joined['arm_pcm_disagree_samples']=int(len(disagree))
                    joined['first_pcm_divergences']=[
                        (int(i),int(arm_pcm[i]),int(pcm[i])) for i in disagree[:24]]
                    joined['arm_pcm_first_32']=arm_pcm[:32].tolist()
                    joined['rust_pcm_first_32']=pcm[:32].tolist()
                    joined['independent_fsk_frames']=len(frames)
                    joined['fdv1_session']=session
                    joined['rust_reference_pcm_samples']=len(pcm)
                    joined['codec_bytes_received']=len(codec)
                    joined['native_codec_oracle_bytes']=len(truth)
                    joined['codec_exact_vs_native_reference']=codec==bytes(truth)
                    joined['received_codec_hex']=codec.hex()
                    joined['native_codec_reference_hex']=bytes(truth).hex()
                    joined['virtual_rf_fsk_rx']=rf_rx.get('fsk')
                    if not session['complete'] or codec!=bytes(truth) or disagree.size:
                        raise RuntimeError(f'Joined virtual RF codec did not validate: {joined}')
            result={'reached_gp0_dma_start':enabled,'quanta':quantum,'fault':str(b.fault),
                    'module_return':fw.module_ret, 'trace':fw.trace,
                    'uart_tail':bytes(b.uart_tx[-800:]).decode(errors='replace'),
                    'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
                    'module_sha256':hashlib.sha256(code).hexdigest(),
                    'module_size':len(code),'arena_size':fw.arena_bytes, 'stack_probe':stack_observation,'resource_trace':resource_trace, 'resource_counts':resource_counts, 'codebook_header':artifacts['cb'][:32].hex(), 'deck_len':len(artifacts['deck']),
                    'firmware_gp0_pcm_pointer':ptr,'rf_status':b.rf_backend.tx_status(), 'joined':joined,
                    'library_layout_used':library_layout, 'KUL2_library_supported':packed_linked,
                    'kul2_locator_mode':locator_mode,
                    'safe_for_hardware_flash':False, 'physical_transmission_tested':False}
            if not enabled:raise RuntimeError(json.dumps(result))
            if packed_linked and stack_probe:
                qualify_packed_callback_stack(stack_observation,locator_mode=locator_mode)
            return result
        finally:fw.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--elf',type=Path,required=True);p.add_argument('--image',type=Path,required=True);p.add_argument('--tree',type=Path,default=Path('.'));p.add_argument('--quanta',type=int,default=70000);p.add_argument('--halves',type=int,default=0);p.add_argument('--library-layout',choices=('legacy','packed'),default='legacy');p.add_argument('--stack-probe',action='store_true');p.add_argument('--report',type=Path)
    p.add_argument('--fixture-profile',choices=('repeated','staged','recorded-repeated'),default='repeated')
    p.add_argument('--gp0-pga-code',choices=(0,12),type=int,default=0,
                   help='Linked ARM REG18 experiment: code 12 is opt-in and must restore exact baseline')
    p.add_argument('--source-raw',type=Path,help='Private 4096-byte original CRC-verified GP0 popcounts')
    p.add_argument('--source-provenance',type=Path,help='Companion strictly verified original RF source manifest')
    p.add_argument('--foreground-profile',choices=('steady','jitter'),default='steady')
    p.add_argument('--progress-every',type=int,default=0)
    p.add_argument('--pdm-group-rate',type=int,default=87260,
                   help='Modeled source popcount groups/s; 93050 is inferred from prior RF PCM, not directly measured')
    p.add_argument('--auto-cap',action='store_true',
                   help='Keep virtual PTT held and require the module to stop at 20s, then drain cleanly')
    a=p.parse_args();r=run(a.elf,a.image,a.tree,a.quanta,a.halves,a.library_layout,a.stack_probe,
                            a.fixture_profile,a.foreground_profile,a.progress_every,a.pdm_group_rate,a.auto_cap,
                            a.gp0_pga_code,a.source_raw,a.source_provenance)
    if a.report:a.report.write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2))
