"""Read-only linked-image audit and full-board simulation of the resident probe."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
from k6_ram0_audit import audit
from k6_user_store_migrate import compact,BASE,END


def qualify(image:Path,elf:Path):
    from sim.k6emu.__main__ import K6Board
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0
    symbols={p[-1]:(int(p[0],16),int(p[1],16))
             for l in subprocess.check_output(['llvm-nm','-S',str(elf)],text=True).splitlines()
             if len(p:=l.split())==4}
    layout=audit(str(elf),'stack')
    addr,size=symbols['K6_SHARED_RESIDENT']
    floor=symbols['__euninit'][0];top=symbols['_stack_start'][0]
    assert size==976 and 0x20001028<=addr<addr+size<=floor
    assert not any(name.endswith('K6MB_BUS') for name in symbols), 'duplicate mailbox'
    assert layout['ram0_free']>=256 and layout['stack_reservation']>=4096
    assert image.stat().st_size<=122880
    with tempfile.TemporaryDirectory() as tmp:
        spi=bytearray(b'\xff'*(2*1024*1024))
        spi[0xb000:0xb004]=b'AURA'
        spi[BASE:END]=compact({})[0]
        path=Path(tmp)/'spi.bin';path.write_bytes(spi)
        b=K6Board(image,spi_image=path,adc_inputs={0:0,1:0},collect_mmio=False)
        samples=[];init_hits=[]
        def hook(uc,address,size,data):
            if data=='battery':samples.append(uc.reg_read(UC_ARM_REG_R0))
            else:init_hits.append(address)
        for name,kind in [('k6_shared_probe_battery','battery'),('k6_shared_probe_init','init')]:
            pc=symbols[name][0]&~1
            b.uc.hook_add(UC_HOOK_CODE,hook,kind,begin=pc,end=pc)
        for i in range(18):
            b.run(12000000,2048)
            if b.fault or b.powered_off:raise RuntimeError(str(b.fault))
            if len(samples)>=5:break
        assert len(init_hits)==1 and len(samples)>=5 and samples[:5]==[0]*5
        state=bytes(b.uc.mem_read(addr,size))
        assert state[720:722]==bytes([1,1]),state[708:724].hex()
        assert state[740:746]==bytes([0,0,2,1,1,11]) # trusted ERROR/ACK
        assert state[754:765]==b'LOW BATTERY'
        # The host's own stack watermark, not a measured hardware high-water.
        stack=bytes(b.uc.mem_read(floor,top-floor))
        painted=0
        for i in range(0,len(stack),4):
            if stack[i:i+4]!=b'\xa5'*4:break
            painted+=4
        assert painted>=256, f'probe stack paint remaining: {painted}'
        return dict(layout=layout,resident_address=hex(addr),resident_bytes=size,
                    flash_bytes=image.stat().st_size,image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                    virtual_ms=b.cycles/96000,battery_polls=len(samples),notice_count=state[720],
                    painted_stack_remaining=painted,fault=b.fault)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path);p.add_argument('elf',type=Path)
    a=p.parse_args();print(json.dumps(qualify(a.image,a.elf),indent=2))
