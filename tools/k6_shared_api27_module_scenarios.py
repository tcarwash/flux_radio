#!/usr/bin/env python3
"""Real compiled K6 module/API27/C-Rust mailbox tests in a virtual radio.

Requires a *copied*, cable-only CRC loader, linked C/Rust shared resident
object, and a matching image/ELF. Deliberately refuses an unlinked, unqualified
image. No physical radio, serial cable, flash writes, signing keys or RF.
Optional AFSK cases key/unkey only the virtual K6Board and observe virtual
USART1 ISR handling; this is NOT proof of physical RF or IRQ safety.
Run after tools/k6_shared_api27_c_loader_probe.py and a fresh Cargo build.

The main SRAM stack and borrowed module arena use different stacks. Paint
bytes can be reset by firmware after a run, so continuous SP samples and
the module's own reported stack_free supplement the end watermark.
Pass --scenarios host,kiss,api27,afsk,serialstress,afskburst for all six.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_api27_profile_gate import verify
from k6_user_store_migrate import BASE, END, compact

SOURCES = {
    "host": ("hostprobe.c", 6, 42),
    "kiss": ("shared_kiss_probe.c", 14, 0),
    "api27": ("api27_owner_probe.c", 27, 27),
    "afsk": ("shared_afsk_probe.c", 13, 0),
    "serialstress": ("shared_kiss_stress_probe.c", 14, 64),
    "afskburst": ("shared_afsk_burst_probe.c", 13, 0),
}
SLOT=29
SERIAL=0x6B60001D


def symbols(elf: Path) -> dict:
    table = {}
    for row in subprocess.check_output(["llvm-nm","-S","-C",str(elf)],text=True).splitlines():
        parts=row.split()
        if len(parts)==4:
            table[parts[-1]]=(int(parts[0],16),int(parts[1],16))
    return table


def run_case(image: Path, table: dict, name: str) -> dict:
    import unicorn
    from modem import k6mod
    from sim.k6emu.__main__ import K6Board

    source, level, return_code=SOURCES[name]
    code, entry=k6mod.build(str(ROOT/"c/k6/mod"/source))
    assert k6mod.module_name(code) in ("HOST PROBE","KISS PROBE","API27 AUDIT","AFSK PROBE","KISS IRQ","AFSK BURST")
    # The copied image MUST use KM_CABLE_ONLY; real private signing keys are
    # neither required nor consulted. An incompatible image must FAIL.
    module=k6mod.image(code,entry,SERIAL,None,level=level,lib=SLOT)
    owner_keys = ["K6_SHARED_RESIDENT"] if "K6_SHARED_RESIDENT" in table else [
        k for k in table if k.endswith("K6MB_BUS")]
    if len(owner_keys) != 1:
        raise ValueError("ambiguous linked API27 owner")
    resident, resident_bytes = table[owner_keys[0]]
    main_floor=table["__euninit"][0]
    main_top=table["_stack_start"][0]
    arena, arena_size=next(v for k,v in table.items() if
                           k.endswith("::hal::arena::ARENA"))
    pending=next(v[0] for k,v in table.items() if k.endswith("::PENDING_LIB_SLOT"))
    km_run=table["km_run_on_stack"][0]&~1
    if resident_bytes not in (708, 976):
        raise ValueError("unexpected API27 bus layout")

    with tempfile.TemporaryDirectory(prefix="k6-shared-api27-") as tmp:
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({SLOT:module})[0]
        seed=Path(tmp)/"spi.bin"
        seed.write_bytes(spi)
        board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:0},
                      collect_mmio=False)
        board.run(70_000_000,2048)
        if board.fault:
            raise RuntimeError(f"{name}: boot fault: {board.fault}")
        starts=[]
        tracking={"min_main_sp":main_top,"min_arena_sp":arena+arena_size,
                  "main_samples":0,"arena_samples":0,"static_sp_samples":0,
                  "writes":0}
        def entry_hook(uc,address,size,_):
            starts.append(board.cycles)
            if name=="kiss":
                # Same safe single-byte input as the existing KISS fixture.
                board.inject_uart_rx(b"\xdb")
            elif name in ("serialstress", "afsk", "afskburst"):
                # Exercise real virtual USART1 IRQ traffic during a synchronous
                # module. The AFSK case also verifies TX eventually unkeys.
                board.inject_uart_rx(bytes(range(64)))
        board.uc.hook_add(unicorn.UC_HOOK_CODE,entry_hook,begin=km_run,end=km_run)

        # Track SP on *every* SRAM write during a module dispatch, not just
        # at the end, when firmware may have repainted the stack.
        def write_hook(uc,access,address,size,value,_):
            sp=uc.reg_read(board.arm.UC_ARM_REG_SP)
            tracking["writes"]+=1
            if main_floor<=sp<=main_top:
                tracking["main_samples"]+=1
                tracking["min_main_sp"]=min(sp,tracking["min_main_sp"])
            elif arena<=sp<=arena+arena_size:
                tracking["arena_samples"]+=1
                tracking["min_arena_sp"]=min(sp,tracking["min_arena_sp"])
            elif arena+arena_size<sp<main_floor:
                tracking["static_sp_samples"]+=1
        board.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE,write_hook,
                          begin=arena,end=main_top-1)
        marker=len(board.uart_tx)
        board.uc.mem_write(pending,bytes([SLOT]))
        # Poll actual application return, not merely the fact that kl_load
        # found a slot. The Rust callback and C module must complete.
        report_line=b"K6 MOD ret="+str(return_code).encode()+b" "
        for _ in range(24):
            board.run(3_000_000,2048)
            if board.fault or board.powered_off:break
            if report_line in board.uart_tx[marker:]:break
        output=bytes(board.uart_tx[marker:])
        if board.fault or board.powered_off:
            raise RuntimeError(f"{name}: M0 fault/shutdown: {board.fault}")
        if len(starts)!=1 or report_line not in output:
            raise RuntimeError(f"{name}: real module dispatch failed (entry {len(starts)}): "+
                               repr(output[-250:]))
        if tracking["main_samples"]==0 or tracking["min_main_sp"]<main_floor+512:
            raise RuntimeError(f"{name}: main stack margin unproven: {tracking}")
        if tracking["static_sp_samples"]:
            raise RuntimeError(f"{name}: SP entered resident static region: {tracking}")
        if tracking["arena_samples"]==0:
            raise RuntimeError(f"{name}: no module/borrowed arena stack seen")
        if name=="kiss":
            if b"\xc0\x00\xdb\xc0" not in output or board.uart_rx:
                raise RuntimeError("KISS framing or injected byte delivery failed")
        if name=="serialstress":
            if (b"\xc0\x00\x40\xe0\x07\xc0" not in output or board.uart_rx
                    or board.uart_irq_handler is None):
                raise RuntimeError("64-byte USART1 IRQ/KISS checksum or drain failure")
        if name in ("afsk", "afskburst"):
            if (output.count(b"K6 MOD tx on hz=144390000") != 1
                    or output.count(b"K6 MOD tx off") != 1):
                raise RuntimeError("virtual AFSK transmitter did not key and unkey exactly once")
            if b"K6 MOD tx timeout" in output or board.uart_rx or board.uart_irq_handler is None:
                raise RuntimeError("virtual AFSK timeout or UART IRQ contention failure")
            if name=="afskburst" and b"K6 MOD say AFSK burst complete" not in output:
                raise RuntimeError("128-bit AFSK burst did not complete")
        if name=="host" and b"K6 MOD say host probe done" not in output:
            raise RuntimeError("HOST scratch/LCD probe did not complete")
        if name=="api27":
            if b"K6 MOD say API27 probe passed" not in output:
                raise RuntimeError("API27 Rust callbacks did not complete")
            state=bytes(board.uc.mem_read(resident,resident_bytes))
            if state[1]!=1 or state[2]!=0 or int.from_bytes(state[4:8],"little")!=1:
                raise RuntimeError(f"API27 mailbox RX ring mismatch: {state[:16].hex()}")
            if resident_bytes==976:
                # Inbox builds have the extra C-native notice shelf.
                # A notification-engine host publishes metadata for the
                # accepted API27 RX frame *in addition* to the trusted
                # low-battery notice; this is not a second notification bus.
                new_rx="k6_shared_notice_radio_frame" in table
                wanted=2 if new_rx else 1
                if (state[720]!=wanted or state[721]!=wanted or
                    state[754:765]!=b"LOW BATTERY" or
                    (new_rx and state[810:818]!=b"RX FRAME")):
                    raise RuntimeError(
                        f"C notice count={state[720]} unread={state[721]} "
                        f"battery={state[754:765]!r} radio={state[810:818]!r}")
        # Actual module stack service reports its own stack_free, a distinct
        # region from the C resident object/main stack.
        import re
        found=re.search(rb"stack_free=(\d+) B",output)
        if not found:
            raise RuntimeError("module stack_free diagnostic missing")
        module_free=int(found.group(1))
        if module_free<512:
            raise RuntimeError(f"module stack too close to guard: {module_free}")
        return {
            "scenario":name,"module_abi":level,"return_code":return_code,
            "module_entered":len(starts),
            "module_stack_free_reported":module_free,
            "main_stack_min_sp":hex(tracking["min_main_sp"]),
            "main_stack_margin_from_bss":tracking["min_main_sp"]-main_floor,
            "arena_sp_min":hex(tracking["min_arena_sp"]),
            "static_sp_samples":tracking["static_sp_samples"],
            "captured_main_writes":tracking["main_samples"],
            "captured_arena_writes":tracking["arena_samples"],
            "uart_irq_vector_observed":board.uart_irq_handler is not None,
            "virtual_ms":round(board.cycles/96000,2),
            "cpu_fault":board.fault,
            "physical_radio_access":False,
            "rf_activity_probed_in_virtual_radio": name in ("afsk", "afskburst"),
        }


def qualify(image: Path, elf: Path, scenarios=tuple(SOURCES)) -> dict:
    gate=verify(elf,image)
    # Refuse a stale or nonmatching binary even when its size fits the ELF.
    with tempfile.TemporaryDirectory(prefix='k6-api27-elf-') as tmp:
        rebuilt=Path(tmp)/'app.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(rebuilt)],check=True)
        if rebuilt.read_bytes()!=image.read_bytes():
            raise ValueError('firmware image is not the exact supplied ELF')
    table=symbols(elf)
    # Virtual UART may include raw KISS bytes; keep machine-readable stdout
    # strictly JSON, and retain diagnostics in the raised exception on error.
    with open(os.devnull,'w') as sink, contextlib.redirect_stdout(sink):
        cases=[run_case(image,table,name) for name in scenarios]
    return {"gate":gate,"scenarios":cases,"passed":True,
            "unqualified":["physical UART cable install/readback",
                           "Sotto mic/decoder DMA and RF RX/TX",
                           "nested or higher-rate non-USART1 IRQ contention",
                           "hardware current/wakeup behavior"]}


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path)
    p.add_argument("elf",type=Path)
    p.add_argument("--scenarios",default="host,kiss,api27",
                   help="Comma-separated: host,kiss,api27,afsk,serialstress,afskburst")
    a=p.parse_args()
    cases=tuple(a.scenarios.split(","))
    if not cases or len(set(cases))!=len(cases) or any(c not in SOURCES for c in cases):
        p.error("scenarios must be distinct from host,kiss,api27,afsk,serialstress,afskburst")
    print(json.dumps(qualify(a.image,a.elf,cases),indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
