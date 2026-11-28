"""Combined Sotto codec + real TIM17 ISR + RFIC modeled completion.
Uses the actual compiled firmware ISR, but synthetic pin input and virtual
cycles. It does not prove physical timing, RF spectrum or audio fidelity.
"""
import os,struct,subprocess
from pathlib import Path
import pytest
from test_k6_capability_sim import simulated_radio
from modem import k6mod
from k6_user_store_migrate import compact,BASE,END
from sim.k6emu.__main__ import TIM17, SYSCFG_CFGR1, RAM_BASE, FLASH_BASE
ROOT=Path(__file__).resolve().parents[1]
def test_live_mix_with_real_tim17_isr(simulated_radio,tmp_path):
    """Real installed encoder + host resource reads during guarded TX.
    Inject timed synthetic PCM into the actual host ring (the ISR is tested
    separately above) and model completion on the RFIC bus. Not RF evidence."""
    from tools.k6_sotto_module import adapt
    from tests.test_k6_sotto_module import artifacts as _artifacts
    from tools.k6_sotto_ivf_deck import build_deck,SLIM_CELLS
    from modem import pager
    import ctypes,zlib
    from tools.k6_sotto_module import FIXED
    image=os.getenv("K6_SIM_ASYNC_IMAGE");elf=os.getenv("K6_SIM_ASYNC_ELF")
    if not image or not elf:pytest.skip("set API29 image and ELF")
    old_layout=False
    from tempfile import TemporaryDirectory
    from tools.k6_sotto_module import FIXED
    with TemporaryDirectory() as d:
        Path(d,'sotto_slim_context.inc').write_text(adapt((FIXED/'sotto_fx_slim.c').read_text()))
        flags=[*k6mod.CFLAGS,'-I'+d,'-I'+str(FIXED),'-I'+str(ROOT/'c/k6/mod'),'-isystem',str(FIXED/'cm4/inc'),'-DSOTTO_V36','-DSOTTO_PITCH_THIRD','-DFX_NARROW_MUL','-DSOTTO_HOST_RESOURCES','-DSOTTO_DIAG_HOLD_MS=20u','-DSOTTO_DIAG_REQUIRED_BLOCKS=35u','-Wno-unused-function','-Wno-unused-const-variable','-Wno-unused-variable']
        path=ROOT/'c/k6/mod/sotto_mix_diag.c'
        if old_layout:
            # Rebuild the original crashed source: the 758-byte mix_t
            # previously put 32-bit encoder state at address 2 mod 4.
            old=path.read_text().replace('scratch+MIX_ENCODER_OFF','scratch+sizeof(*s)')
            old=old.replace('    if(((uintptr_t)e & (_Alignof(slim_enc_t)-1u))!=0u)return -3;','')
            path=Path(d,'unaligned.c');path.write_text(old)
        code,entry=k6mod.build(str(path),cflags=flags)
        assert len(code)+24<=10240
    so=tmp_path/"tables.so"
    subprocess.run(["cc","-shared","-fPIC",str(FIXED/"fx_tables.c"),"-o",str(so)],check=True)
    c=ctypes.CDLL(str(so))
    table=b"".join(bytes((ctypes.c_char*n).in_dll(c,f"fx_cb{i}")) for i,n in enumerate((10240,10240,5120,5120)))
    h=bytearray(32);struct.pack_into("<4sHHI",h,0,b"K6CB",1,20,len(table))
    h[12:17]=bytes([4,9,9,8,8]);struct.pack_into("<I",h,24,zlib.crc32(table));struct.pack_into("<I",h,28,zlib.crc32(h[:28]))
    deck=k6mod.image(build_deck(SLIM_CELLS.read_text()),0,1,None,level=5,lib=14,cards=True)
    port=simulated_radio(Path(image).read_bytes(),cable_only=True);b=port.board;u=b.ucmod
    b.fd_regs[0]=0x4829
    b.flash_data[0x100000:0x100000+len(h)+len(table)]=bytes(h)+table
    env=k6mod.image(code,entry,123,None,level=29,lib=24)
    b.flash_data[BASE:END]=compact({14:deck,24:env})[0]
    before=bytes(b.flash_data)
    # Hardware Cortex-M0 raises HardFault on unaligned word access.
    # Unicorn's default CPU model permits it, so enforce the architecture
    # explicitly inside the scratch area. This caught the real layout bug.
    bad_word_accesses=[]
    arena_start=0x20001678+len(code)
    arena_end=0x20001678+14400
    def strict_alignment(uc,access,addr,size,value,_):
        if size==4 and addr&3:
            bad_word_accesses.append((access,addr,size))
    b.uc.hook_add(u.UC_HOOK_MEM_READ|u.UC_HOOK_MEM_WRITE,strict_alignment,
                  begin=arena_start,end=arena_end-1)
    sym={}
    for row in subprocess.check_output(["llvm-nm","-S","-C",elf],text=True).splitlines():
        parts=row.split(None,3)
        if len(parts)==4:sym[parts[3]]=int(parts[0],16)
    v=RAM_BASE+4*38
    oldvec=bytes(b.uc.mem_read(v,4))
    def alias(uc,access,addr,size,value,data):
        if b.regs.get(SYSCFG_CFGR1,0)&3==3:uc.mem_write(addr-RAM_BASE,value.to_bytes(size,"little"))
    b.uc.hook_add(u.UC_HOOK_MEM_WRITE,alias,begin=v,end=v+3)
    b.set_gpio("A",10,1);b.uc.mem_write(sym["aura::app::pager::PENDING_LIB_SLOT"],b"\x18")
    # Keep PTT released through preflight; then emulate the operator.
    first=None;capture=None;released=False;samples=0
    frames=[];fifo=[];rf_deadline=None;sent_held=0
    oldpins=b._fd_pin_change
    def pins(prev,new):
        nonlocal rf_deadline,sent_held
        n=len(b.fd_writes);before_read=b.fd_read_mode
        oldpins(prev,new)
        if len(b.fd_writes)>n:
            reg,val=b.fd_writes[-1]
            if reg==0x02:b.fd_regs[0x0c]=0
            if reg==0x59 and val==0x80f8:fifo.clear()
            if reg==0x5f:fifo.append(val)
            if reg==0x59 and val==0x08f8:
                assert len(fifo)==33 and fifo[-1]==0xa55a
                frames.append(struct.pack("<33H",*fifo))
                sent_held+=not released
                rf_deadline=b.cycles+152*96000
            if reg==0x59 and val==0x00f8:rf_deadline=None
        if not before_read and b.fd_read_mode and b.fd_read_addr==0x0c and rf_deadline is not None and b.cycles>=rf_deadline:
            b.fd_regs[0x0c]=1
    b._fd_pin_change=pins
    oldirq=b._service_uart_irq
    real_irq_count=0; next_due=None; max_backlog=0; masked_callbacks=0; long_masked=[]; worst_pc=0
    arm=b.arm
    def irq():
        nonlocal first,capture,real_irq_count,next_due,max_backlog,masked_callbacks,worst_pc
        oldirq()
        if first is None and b"K6 MOD run serial=" in bytes(b.uart_tx):first=b.cycles
        if first is not None and capture is None and b.cycles-first>=20*96000:
            b.set_gpio("A",10,0)
        ring=int.from_bytes(b.uc.mem_read(sym["aura::hal::pcm_capture::RING"],4),"little")
        if ring and capture is None:capture=b.cycles
        if not (b.regs.get(TIM17,0)&1 and b.nvic_enabled&(1<<22)):
            next_due=None;return
        if next_due is None:next_due=b.cycles+12000
        masked=bool(b.uc.reg_read(arm.UC_ARM_REG_PRIMASK)&1)
        if masked:
            masked_callbacks+=1
            if b.cycles>=next_due:long_masked.append((b.cycles-next_due,b.uc.reg_read(arm.UC_ARM_REG_PC)))
        if b.cycles<next_due or masked:return
        # Require individual 125us samples; do not quietly skip a missed window.
        if b.cycles-next_due>=12000:
            if b.cycles-next_due>max_backlog:
                max_backlog=b.cycles-next_due;worst_pc=b.uc.reg_read(arm.UC_ARM_REG_PC)
        next_due+=12000
        assert b.regs.get(SYSCFG_CFGR1,0)&3==3
        handler=int.from_bytes(b.uc.mem_read(v,4),"little")
        assert handler==(sym["aura::hal::pcm_capture::isr"]|1)
        regs=[getattr(arm,"UC_ARM_REG_R"+str(i)) for i in range(13)]+[
            arm.UC_ARM_REG_SP,arm.UC_ARM_REG_LR,arm.UC_ARM_REG_PC,
            arm.UC_ARM_REG_XPSR,arm.UC_ARM_REG_PRIMASK]
        saved=[(r,b.uc.reg_read(r)) for r in regs]
        b.regs[TIM17+0x10]=1
        b.uc.reg_write(arm.UC_ARM_REG_LR,RAM_BASE|1)
        b.uc.emu_start(handler,RAM_BASE,count=15000)
        assert b.uc.reg_read(arm.UC_ARM_REG_PC)==RAM_BASE
        for r,value in saved:b.uc.reg_write(r,value)
        real_irq_count+=1
    b._service_uart_irq=irq
    for _ in range(900):
        b.run(160000,quantum=32)
        assert not b.fault,b.fault
        if b"K6 MOD ret=" in bytes(b.uart_tx):break
    else:pytest.fail("integrated module did not return")
    log=bytes(b.uart_tx)
    print(log[-600:],len(frames),real_irq_count,sent_held, 'misaligned_words',bad_word_accesses[:5])
    if old_layout:
        assert bad_word_accesses, "Old layout must demonstrate misaligned word access"
        return
    assert not bad_word_accesses, "Cortex-M0 would HardFault on misaligned access"
    print('IRQ MODEL',{'count':real_irq_count,'max_lateness_cycles':max_backlog,'worst_pc':hex(worst_pc),'masked_callbacks':masked_callbacks,'masked_examples':long_masked[:8]})
    assert real_irq_count>=2500,real_irq_count
    assert b"K6 MOD ret=77 " in log and sent_held>0 and len(frames)==1
    plain=[bytes(x^y for x,y in zip(p[:64],pager.pn9(64))) for p in frames]
    assert all(pager.crc16_ccitt(p[:62])==int.from_bytes(p[62:],"big") for p in plain)
    assert plain[0][0]==0xa9 and plain[0][1]==112 and plain[0][5]==8
    assert b.uc.mem_read(v,4)==oldvec and b.nvic_enabled&(1<<22)==0
    assert b.fd_regs.get(0x36,0)&0x80==0
    assert bytes(b.flash_data)==before
