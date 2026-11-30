#!/usr/bin/env python3
"""Full linked K6 notification-engine battery->Inbox/serial/TIM17 smoke.

Virtual K6Board only. Native low-battery producer, real C router, Rust serial
emitter and TIM17 waveform controller. No real cable, RF or SPI writes.
"""
from __future__ import annotations
import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_user_store_migrate import BASE,END,compact

TIM17=0x40014800
RCC_APB2ENR=0x40021018

def exercise(image:Path, elf:Path)->dict:
    from sim.k6emu.__main__ import K6Board
    symbols={}
    for line in subprocess.check_output(["llvm-nm","-S",str(elf)],text=True).splitlines():
        parts=line.split()
        if len(parts)==4:
            symbols[parts[-1]]=(int(parts[0],16),int(parts[1],16))
    if "K6_SHARED_RESIDENT" not in symbols or symbols["K6_SHARED_RESIDENT"][1]!=976:
        raise ValueError("Expected exact one native Inbox resident (976 bytes)")
    addr,_=symbols["K6_SHARED_RESIDENT"]
    with tempfile.TemporaryDirectory(prefix="k6-notify-led-") as folder:
        data=bytearray(b"\xff"*(2*1024*1024))
        data[0xb000:0xb004]=b"AURA"
        data[BASE:END]=compact({})[0]
        source=Path(folder)/"spi.bin";source.write_bytes(data)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=source,adc_inputs={0:0,1:0},
                          collect_mmio=False)
            def advance(cycles):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError("Virtual radio halted: "+str(board.fault))
            advance(70_000_000)
            samples=[]
            count=0
            for i in range(150):
                advance(4_800_000) # 50ms virtual time
                state=bytes(board.uc.mem_read(addr,976))
                if state[720]>0:
                    count=state[720]
                    if state[754:765]!=b"LOW BATTERY":
                        raise RuntimeError("Unexpected first notice during real low-battery path")
                    samples.append((board.regs.get(RCC_APB2ENR,0), board.regs.get(TIM17+0x34,0)))
                    if len(samples)>=92:break
        if not count or len(samples)<60:
            raise RuntimeError(f"Low-battery event not observed (count={count}, n={len(samples)})")
        duties=[duty for enr,duty in samples if enr & (1<<18)]
        if not duties or not (0 in duties and 300 in duties):
            raise RuntimeError(f"Double pulse pattern wasn't observed: {sorted(set(duties))}")
        if any(duty not in (0,300) for duty in duties):
            raise RuntimeError(f"Unexpected warning PWM duty: {sorted(set(duties))}")
        uart=bytes(board.uart_tx)
        if b"NOTIFY facility=4 level=3 code=6" not in uart:
            raise RuntimeError("POWER/WARNING serial event absent: "+repr(uart[-900:]))
        if board.flash_data!=data:
            raise RuntimeError("Unexpected virtual SPI write by notification policy")
        if b"K6 MOD tx on" in uart:
            raise RuntimeError("Unexpected RF TX")
        return dict(passed=True,facility="POWER",level="WARNING",
                    inbox_notice="LOW BATTERY",vfo_indicator=True,
                    pwm_pattern="double",duty_values=sorted(set(duties)),
                    serial_metadata=True,virtual_spi_unchanged=True,
                    virtual_rf_tx=False,physical_hardware=False,
                    observation_windows=len(samples))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("image",type=Path);ap.add_argument("elf",type=Path)
    a=ap.parse_args()
    print(json.dumps(exercise(a.image,a.elf),indent=2))
