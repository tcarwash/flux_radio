#!/usr/bin/env python3
"""Offline real K6 cable loader -> C module runner -> ARM API31 -> Sotto IQ.

Unlike k6_sotto_rx4800_firmware_gate.py, this does NOT inject a ModCtx or
directly call the API31 callback. Booted Aura's own C cable packet verifier
accepts a CRC32-tagged, 26-chunk level-31 module image, then compiled Rust
run_module creates a real ModCtx and invokes km_run_on_stack / km_run. The
compiled C module parses the received FDV1 session from SoapyFang virtual IQ.

The cable packets enter at the real compiled km_cable_packet function from a
CPU test harness, NOT through a full UART/CPS serial session, physical radio,
SPI library slot, or flash installation. This uses the cable-only CRC32
development image, NOT the production keyed SipHash authorization path.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from modem import k6mod
from sim.k6emu.__main__ import K6Board
from sim.k6emu.rf.backend import RFBackend
from sim.k6emu.rf.virtual_link import AirSource,Channel
from tools.k6_fsk_virtual_link import HZ
from tools.k6_sotto_opt_bench import mixed_pcm
from tools.k6_sotto_rx4800_firmware_gate import STOP,FCPU,matching_image,symbols
from tools.k6_sotto_virtual_link import prepare,trial

CALLBACK="aura::app::pager::mod_fsk4800_rx"
ENTRY="aura::app::pager::run_module"
CABLE="km_cable_packet"
STACK="km_run_on_stack"
RUN="km_run"
ENTER_TX="<aura::device::radio::Radio>::enter_tx"
ENTER_TX_PA="<aura::device::radio::Radio>::enter_tx_with_pa"
SRC=ROOT/"tests/data/k6/sotto_rx31_call_emu.c"


def linked_symbols(elf:Path, *, require_rx:bool=True):
    names=(CALLBACK,ENTRY,CABLE,STACK,RUN) if require_rx else (ENTRY,CABLE,STACK,RUN)
    rows=subprocess.check_output(["llvm-nm","--demangle",str(elf)],
                                 text=True,timeout=20).splitlines()
    found={}
    for row in rows:
        f=row.split(maxsplit=2)
        if len(f)!=3:
            continue
        try:
            v=int(f[0],16)
        except ValueError:
            continue
        if f[2] in names:
            found[f[2]]=v
    if len(found)!=len(names):
        raise RuntimeError(f"Missing linked ARM symbols: {sorted(set(names)-set(found))}")
    # The normal RX-only image has the original Radio::enter_tx symbol.
    # A PA-muted async-FSK build also exports Radio::enter_tx_with_pa,
    # and the ordinary wrapper may be inlined. Require one real entry.
    for line in rows:
        f=line.split(maxsplit=2)
        if len(f)!=3 or f[2] not in (ENTER_TX,ENTER_TX_PA): continue
        try:found[f[2]]=int(f[0],16)
        except ValueError:continue
    if ENTER_TX not in found and ENTER_TX_PA not in found:
        raise RuntimeError("Missing linked Radio TX entry in firmware ELF")
    return found


class Dispatcher:
    def __init__(self,elf:Path,image:Path,api_names:list[str],*,require_rx:bool=True,
                 flash_overrides:dict[int,bytes]|None=None,
                 boot_instructions:int=6_000_000,chip:int=0x4829):
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R0
        self.syms=symbols(elf,require_rx=require_rx)
        self.linked=linked_symbols(elf,require_rx=require_rx)
        # Derive cable ingress capacity from the *linked* SRAM arena. The
        # expanded 14,976 B GP0 voice host is not the legacy 11,776 B host.
        # Refuse anything outside the two reviewed layouts rather than
        # silently staging a module into an unverified memory range.
        arenas=[]
        for row in subprocess.check_output(
                ["llvm-nm","-S","--demangle",str(elf)],text=True,timeout=20).splitlines():
            f=row.split(maxsplit=3)
            if len(f)==4 and f[3]=="aura::hal::arena::ARENA":
                arenas.append((int(f[0],16),int(f[1],16)))
        if len(arenas)!=1 or arenas[0][0]!=self.syms["arena"] or arenas[0][1] not in (11776,14976):
            raise RuntimeError(f"Unqualified linked cable/module arena: {arenas}")
        self.arena_bytes=arenas[0][1]
        if self.syms["arena"]+self.arena_bytes>0x20005ff0:
            raise RuntimeError("Linked module arena crosses protected main-stack boundary")
        self.require_rx=require_rx
        self.board=K6Board(image,collect_mmio=False,capture_tx_events=True)
        self.board.flash_data[0xB000:0xB004]=b"AURA"  # virtual flash-map sentinel
        # Seed a *virtual* external NOR image before firmware boot so the
        # boot-time library scan sees exactly the resources used by modules.
        # This affects only the in-process K6Board, never attached hardware.
        for start,payload in (flash_overrides or {}).items():
            if not isinstance(start,int) or not isinstance(payload,bytes) or start<0x100000 or start+len(payload)>0x200000:
                raise ValueError("Virtual resource flash override outside read-only NOR data area")
            self.board.flash_data[start:start+len(payload)]=payload
        if not 6_000_000<=boot_instructions<=24_000_000:
            raise ValueError("Unqualified K6 ARM boot instruction limit")
        if chip!=0x4829:self.board.fd_regs[0]=chip  # the Orange's driver sees its own chip from the start
        self.board.run(boot_instructions,1024)
        if self.board.fault:
            raise RuntimeError(f"Firmware boot fault: {self.board.fault}")
        # The linked App's first 512B are mostly blank even when the real
        # boot constructor completed. Qualify the WHOLE actual linked object
        # by its ELF symbol size. Never use an arbitrary first-page byte
        # count to reject valid bare-metal boot.
        app_bounds=[]
        for line in subprocess.check_output(
                ["llvm-nm","-S","--demangle",str(elf)],text=True,timeout=20).splitlines():
            cols=line.split(maxsplit=3)
            if len(cols)==4 and cols[3]=="aura::APP_SLOT":
                app_bounds.append((int(cols[0],16),int(cols[1],16)))
        if len(app_bounds)!=1 or not(512<=app_bounds[0][1]<=4096):
            raise RuntimeError("Missing or implausible compiled full App slot")
        if app_bounds[0][0]!=self.syms["app"] or not(0x20000000<=app_bounds[0][0] and
                app_bounds[0][0]+app_bounds[0][1]<=0x20006000):
            raise RuntimeError("App slot not in physical K6 SRAM")
        app=bytes(self.board.uc.mem_read(*app_bounds[0]))
        if sum(bool(x) for x in app)<10:
            raise RuntimeError("Booted firmware App not initialized")
        self.board.fd_regs[0]=chip  # explicit virtual chip
        self.returned=False
        self.trace={name:0 for name in ("run_module","km_run","km_run_on_stack",
                                        "consumer","api31","radio_enter_tx")}
        self.module_ret=[]
        self.expected_module_entry=None

        def on_stop(uc,_,__,___):
            self.returned=True
            uc.emu_stop()
        self.board.uc.hook_add(UC_HOOK_CODE,on_stop,begin=STOP,end=STOP)
        def on_entry(key):
            def record(*args):
                self.trace[key]+=1
            return record
        hooks=[(ENTRY,"run_module"),(STACK,"km_run_on_stack"),(RUN,"km_run")]
        if require_rx:hooks.append((CALLBACK,"api31"))
        for symbol,key in hooks:
            addr=self.linked[symbol]
            self.board.uc.hook_add(UC_HOOK_CODE,on_entry(key),begin=addr,end=addr)
        for symbol in (ENTER_TX,ENTER_TX_PA):
            if symbol in self.linked:
                addr=self.linked[symbol]
                self.board.uc.hook_add(
                    UC_HOOK_CODE,on_entry("radio_enter_tx"),begin=addr,end=addr)
        # km_run_on_stack is a fixed naked ARM/Thumb ABI trampoline.
        # +0x14 is the first instruction after its bl km_run, with module
        # result in R0; asserted against compiled code in this exact image.
        km_return=self.linked[STACK]+0x14
        if self.board.uc.mem_read(km_return,2)!=b"\x08\xbc": # pop {r3}
            raise RuntimeError("km_run_on_stack ABI trampoline layout changed")
        def on_module_result(uc,_,__,___):
            v=uc.reg_read(UC_ARM_REG_R0)
            self.module_ret.append(v if v<2**31 else v-2**32)
        self.board.uc.hook_add(UC_HOOK_CODE,on_module_result,
                               begin=km_return,end=km_return)
        api=int.from_bytes(self.board.uc.mem_read(self.syms["api"],4),"little")
        expected_level=31 if require_rx else 30
        if (api&0xffff,api>>16)!=(1,expected_level):
            raise RuntimeError(f"Compiled Rust host API must be 1/{expected_level}; got {api:#x}")
        # The C header has later API32 workspace members which are NOT
        # compiled into this level30/31 TX host. Verify exact linked
        # table length and the named receiver slot in its prefix, rather
        # than assuming the last C header entry is the receiver.
        tables=[]
        for line in subprocess.check_output(
                ["llvm-nm","-S","--demangle",str(elf)],text=True,timeout=20).splitlines():
            cols=line.split(maxsplit=3)
            if len(cols)==4 and cols[3]=="aura::app::pager::MOD_API":
                tables.append((int(cols[0],16),int(cols[1],16)))
        if len(tables)!=1 or tables[0][0]!=self.syms["api"] or (tables[0][1]-4)%4:
            raise RuntimeError("Compiled Rust host API symbol layout changed")
        ncallbacks=(tables[0][1]-4)//4
        if (not api_names or len(api_names)<ncallbacks or
            api_names.count("mb_version")!=1 or
            api_names[:ncallbacks][-1]!="fsk4800_rx"):
            raise RuntimeError("Wrong compiled level-30/31 C API prefix")
        slot=api_names.index("fsk4800_rx")
        if slot>=ncallbacks:
            raise RuntimeError("Receiver callback index exceeds compiled ABI")
        fn=int.from_bytes(self.board.uc.mem_read(
            self.syms["api"]+4+4*slot,4),"little")
        if require_rx:
            if fn!=(self.linked[CALLBACK]|1):
                raise RuntimeError("Rust API31 table does not point at compiled callback")
        elif fn==0 or (fn&1)==0:
            raise RuntimeError("Transmit-only API30 receiver stub is not a Thumb callback")
        self.rf=None

    def call(self,address:int,*args:int,limit:int=500):
        from unicorn.arm_const import (
            UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
            UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC,
        )
        b=self.board
        self.returned=False
        params=list(args)+[0]*4
        for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),
                             params[:4]):
            b.uc.reg_write(reg,value)
        b.uc.reg_write(UC_ARM_REG_SP,0x20005fe0)
        b.uc.reg_write(UC_ARM_REG_LR,STOP|1)
        b.uc.reg_write(UC_ARM_REG_PC,address|1)
        for _ in range(limit):
            b.run(512,512)
            if self.returned or b.fault:
                break
        if b.fault:
            raise RuntimeError(f"Linked ARM fault: {b.fault}")
        if not self.returned:
            raise RuntimeError(f"Linked ARM entrypoint timed out: {address:#x}")
        v=b.uc.reg_read(UC_ARM_REG_R0)
        return v if v<2**31 else v-2**32

    def verified_cable_stage(self,code:bytes,entry:int,expected_chunks:int|None=None,*,max_call_quanta:int=500):
        from unicorn import UC_HOOK_CODE
        envelope=k6mod.image(code,entry,serial=42,key=None,level=31 if self.require_rx else 30)
        # CPU-side byte input to the real C cable ingress (CRC + replay checks).
        packets=k6mod.packets(envelope,xfer=91,length=64)
        if expected_chunks is not None and len(packets)!=expected_chunks:
            raise RuntimeError("Test fixture upload unexpectedly changed chunk count")
        if not packets or len(packets)>255:
            raise RuntimeError("Invalid cable upload chunk count")
        arena=self.syms["arena"]
        if len(envelope)>self.arena_bytes:
            raise RuntimeError("Module exceeds ELF-qualified cable arena")
        pkt_addr=0x20005000
        self.board.uc.mem_write(pkt_addr,bytes(packets[0][:11])+bytes([packets[0][11]^0x40])+packets[0][12:])
        assert self.call(self.linked[CABLE],pkt_addr,64,arena,self.arena_bytes,limit=max_call_quanta)==-1  # bad CRC
        for index,pkt in enumerate(packets):
            self.board.uc.mem_write(pkt_addr,pkt)
            actual=self.call(self.linked[CABLE],pkt_addr,64,arena,self.arena_bytes,limit=max_call_quanta)
            expected=3 if index==len(packets)-1 else 1
            if actual!=expected:
                raise RuntimeError(
                    f"Compiled cable loader refused valid API31 module: chunk={index+1} "
                    f"actual={actual}, expected={expected}"
                )
        if bytes(self.board.uc.mem_read(arena,len(envelope)))!=envelope:
            raise RuntimeError("Loader mutated or incompletely staged code")
        self.expected_module_entry=arena+16+entry
        def on_consumer(*args):
            self.trace["consumer"]+=1
        self.board.uc.hook_add(UC_HOOK_CODE,on_consumer,
                               begin=self.expected_module_entry,
                               end=self.expected_module_entry)
        return len(packets),len(envelope)

    def virtual_air(self,air):
        if not air.bursts:
            raise RuntimeError("No real ARM Sotto waveform")
        delta=self.board.cycles/FCPU+.1-air.bursts[0].start
        for burst in air.bursts:
            burst.start+=delta
            burst.end+=delta
        # Follow the actual source burst frequency. The legacy virtual
        # fixture is centered at 433.5 MHz, but the compiled live VFO host
        # may emit at a different frequency (e.g. 439.5 MHz).
        center=air.bursts[0].hz
        self.rf=RFBackend(AirSource(air,240000,center))
        self.board.rf_backend=self.rf
        hz=center//10
        self.board.fd_regs[0x38]=hz&0xffff
        self.board.fd_regs[0x39]=hz>>16

    def execute(self,expected_return:int=6,require_rf:bool=True,
                require_radio_tx:bool=False,min_api31_calls:int|None=None,
                on_quantum=None,*,expected_rf_frames:int=6):
        from unicorn.arm_const import (
            UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_SP,
            UC_ARM_REG_LR,UC_ARM_REG_PC,
        )
        b=self.board
        self.returned=False
        for reg,value in ((UC_ARM_REG_R0,self.syms["app"]),
                          (UC_ARM_REG_R1,0x20005800),  # zero-sized SYST token
                          (UC_ARM_REG_SP,0x20005fe0),
                          (UC_ARM_REG_LR,STOP|1),
                          (UC_ARM_REG_PC,self.linked[ENTRY]|1)):
            b.uc.reg_write(reg,value)
        for _ in range(16000):
            b.run(2048,1024)
            if on_quantum is not None and not b.fault and not self.returned:
                on_quantum(self)
            if self.returned or b.fault:
                break
        if b.fault:
            raise RuntimeError(f"Normal K6 dispatcher crashed: {b.fault}")
        if not self.returned:
            raise RuntimeError("Normal K6 module dispatcher hung")
        if not (self.trace["run_module"]==1
                and self.trace["km_run"]==1
                and self.trace["km_run_on_stack"]==1
                and self.trace["consumer"]==1
                and (self.trace["api31"]>100 if require_rf else
                     (self.trace["api31"]>=min_api31_calls if min_api31_calls is not None
                      else self.trace["api31"]==0))
                and (self.trace["radio_enter_tx"]>0 if require_radio_tx
                     else self.trace["radio_enter_tx"]==0)):
            raise RuntimeError(f"Normal execution/PA trace unexpected: {self.trace}")
        if self.module_ret!=[expected_return]:
            raise RuntimeError(f"Real compiled C module returned unexpected value: {self.module_ret}")
        expected_line=f"K6 MOD ret={expected_return} (0x{expected_return&0xffffffff:x})".encode()
        if expected_line not in b.uart_tx:
            raise RuntimeError("Host did not observe successful module return")
        if int.from_bytes(b.uc.mem_read(self.syms["ctx_app"],4),"little")!=0:
            raise RuntimeError("Host leaked module context on return")
        if not require_rf:
            return {}
        fsk=self.rf.status()["fsk_rx"]
        if fsk["frames"]!=expected_rf_frames or fsk["words"]!=33*expected_rf_frames or fsk["overruns"] or fsk["underflows"]:
            raise RuntimeError(f"Normal dispatcher consumed wrong RF frames: {fsk}")
        return fsk

    def close(self):
        self.board.close_rf()


def run(elf:Path,image:Path,tree:Path):
    with tempfile.TemporaryDirectory(prefix="flux-sotto-rx31-dispatch-") as td:
        sha,bytes_=matching_image(elf,image,Path(td))
        art=prepare(tree,Path(td),pcm=mixed_pcm())
        proof=trial(art,Channel(prefix_every=2),adc_cycles=4800,
                    spi_us=10,capture_rf_frames=True,capture_codec=True,
                    capture_air=True)
        if not proof["session"]["complete"] or proof["received"]!=6:
            raise RuntimeError("Independent ARM TX->IQ baseline failed")
        code,entry=k6mod.build(str(SRC))
        if len(code)+24>10240:
            raise RuntimeError("API31 Cortex-M0 module exceeds arena/code cap")
        dispatch=Dispatcher(elf,image,art["names"])
        try:
            n,envelope=dispatch.verified_cable_stage(code,entry,expected_chunks=26)
            dispatch.virtual_air(proof["virtual_air"])
            fsk=dispatch.execute()
            return dict(
                result="PASS",
                firmware_sha256=sha,firmware_bytes=bytes_,api_level=31,
                module_bytes=len(code),module_envelope_bytes=envelope,
                cable_chunks=n,corrupt_cable_crc_rejected=True,
                cable_crc32_only=True,production_siphash_tested=False,
                real_arm_module_loader=True,real_arm_stack_switch=True,
                real_arm_module_parser=True,
                module_return=dispatch.module_ret[0],
                firmware_run_module_calls=dispatch.trace["run_module"],
                firmware_km_run_calls=dispatch.trace["km_run"],
                firmware_rx31_callbacks=dispatch.trace["api31"],
                firmware_radio_enter_tx_calls=dispatch.trace["radio_enter_tx"],
                rf_packets_expected=proof["received"],
                rf_packets_received=fsk["frames"],
                rf_words_received=fsk["words"],
                fifo_overruns=fsk["overruns"],fifo_underflows=fsk["underflows"],
                module_context_cleared=True,
                source_revision=art["revision"],
                simulated_only=True,physical_hardware_used=False,
                full_uart_cps_session_tested=False,spi_library_install_tested=False,
                receiver_pcm_service_tested=False,
            )
        finally:
            dispatch.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--elf",required=True,type=Path)
    p.add_argument("--image",required=True,type=Path)
    p.add_argument("--sotto-tree",type=Path,required=True)
    p.add_argument("--json",type=Path)
    args=p.parse_args()
    r=run(args.elf.resolve(),args.image.resolve(),args.sotto_tree.resolve())
    if args.json:
        args.json.write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps(r,indent=2))


if __name__=="__main__":
    main()
