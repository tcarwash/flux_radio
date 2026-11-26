"""Run the actual catalog-format module bytes in Cortex-M0 Unicorn.

All API functions except scratch, say and read-only SPI are hard failures.
The independent native upstream encoder provides the exact wire oracle.
No physical device or private PCM is needed.
"""
import ctypes
import struct
import subprocess
import zlib
import pytest

from tools.k6_sotto_module import build,FIXED
from tools.k6_sotto_ivf_deck import build_deck,SLIM_CELLS
from modem import k6mod,pager

@pytest.fixture(scope="module")
def artifacts(tmp_path_factory):
    code,entry=build()
    d=tmp_path_factory.mktemp("sotto-module-ref")
    so=d/"slim.so"
    subprocess.run(["cc","-O2","-shared","-fPIC","-DSOTTO_V36","-DSOTTO_PITCH_THIRD",
                    "-DFX_NARROW_MUL",str(FIXED/"sotto_fx_slim.c"),
                    str(FIXED/"fx_tables.c"),"-o",str(so)],check=True)
    c=ctypes.CDLL(str(so))
    c.slim_enc_bytes.restype=ctypes.c_uint
    for name,n in (("slim_enc_init",1),("slim_encode10",3),("slim_flush",2)):
        getattr(c,name).argtypes=[ctypes.c_void_p]*n
    s=ctypes.create_string_buffer(c.slim_enc_bytes())
    c.slim_enc_init(s)
    x=(ctypes.c_int16*80)()
    out=ctypes.create_string_buffer(6)
    bits=bytearray()
    for block in range(104):
        for i in range(80):
            j=(block*80+i)%40
            x[i]=(min(j,40-j)-10)*(400+(block%8)*20)
        if c.slim_encode10(s,x,out):bits.extend(out.raw)
    while c.slim_flush(s,out):bits.extend(out.raw)
    assert len(bits)==156
    table=b"".join(bytes((ctypes.c_char*n).in_dll(c,f"fx_cb{i}"))
                   for i,n in enumerate((10240,10240,5120,5120)))
    assert zlib.crc32(table)==0xd5856ecd
    h=bytearray(32)
    struct.pack_into("<4sHHI",h,0,b"K6CB",1,20,len(table))
    h[12:17]=bytes([4,9,9,8,8])
    struct.pack_into("<I",h,24,zlib.crc32(table))
    struct.pack_into("<I",h,28,zlib.crc32(h[:28]))
    deck=build_deck(SLIM_CELLS.read_text())
    image=k6mod.image(deck,0,1,None,level=5,lib=14,cards=True)
    return code,entry,bytes(h)+table,image,bytes(bits)

def wire(plain):
    p=bytes(plain)+pager.crc16_ccitt(plain).to_bytes(2,"big")
    return bytes(a^b for a,b in zip(p,pager.pn9(64)))+b"\x5a\xa5"

def expected(bits):
    def ctrl(kind,last,n,segments):
        h=bytearray(62);h[:4]=bytes([0xe2,1,kind,0])
        h[4:12]=b"SOTTOTES";h[12:16]=bytes([112,last,n,segments])
        h[16:20]=b"FDV1";return wire(h)
    packets=[ctrl(1,0,0,0)]
    for i in range(4):
        part=bits[i*48:(i+1)*48]
        h=bytearray(62)
        h[:6]=bytes([0xa9,112+i,0xc0,0,0,len(part)//6])
        h[6:6+len(part)]=part;packets.append(wire(h))
    packets.append(ctrl(2,115,2,4))
    digest=2166136261
    for b in b"".join(packets):digest=((digest^b)*16777619)&0xffffffff
    return f"SOTTO dry FNV {digest:08x}"

def emulate(artifacts,base,room=17000,corrupt=None,packed=False):
    # Deliberately generous synthetic arena for the codec algorithm test.
    # Actual host scratch subtracts its private stack reserve; separate
    # capacity-failure tests gate the physical 11,776/14,976 byte hosts.
    u=pytest.importorskip("unicorn")
    from unicorn import arm_const as a
    code,entry,cb,deck,bits=artifacts
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    m.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_M0)
    m.mem_map(0x20000000,0x10000)
    m.mem_map(0x08000000,0x1000)
    m.mem_write(base,code)
    stop=0x08000000
    m.mem_write(stop,b"\x00\xbe")
    stubs={0x08000100:"say",0x08000104:"scratch",0x08000108:"fl_read",
           0x0800010c:"forbidden"}
    for addr in stubs:m.mem_write(addr,b"\x70\x47")
    api=0x2000d000
    ptrs=[0x0800010d]*22
    # 4-byte header then API function pointers in k6_mod.h.
    ptrs[0]=0x08000101
    ptrs[9]=0x08000105
    ptrs[16]=0x08000109
    m.mem_write(api,struct.pack("<HH",1,5)+struct.pack("<22I",*ptrs))
    scratch=(base+len(code)+8+3)&~3
    available=room-(scratch-(base-16))
    spi=bytearray(b"\xff"*0x100000)
    spi[:len(cb)]=cb
    deckaddr=0x10000+14*0x4000
    if packed:
        from tools.k6_user_store_migrate import compact, locations
        data=compact({3:b"other object",14:deck})[0]
        dirs=locations(data)
        spi[0x10000:0x90000]=data
        deckaddr=0x10000+dirs[14][0]
        if corrupt=="dir-one":spi[0x11008]^=1
        if corrupt=="dir-both":
            spi[0x10008]^=1
            spi[0x11008]^=1
        if corrupt=="dir-overlap":
            # Recompute the CRC to ensure the test checks extent validation
            # rather than just rejecting a stale checksum.
            for off in (0x10000,0x11000):
                spi[off+16+4*14]=spi[off+16+4*3]
                struct.pack_into("<I",spi,off+8,zlib.crc32(spi[off+12:off+1036]))
    else:spi[deckaddr:deckaddr+len(deck)]=deck
    if corrupt=="cb":spi[50]^=1
    if corrupt=="deck":spi[deckaddr+32]^=1
    calls=[];reads=0
    def hook(uc,addr,size,data):
        nonlocal reads
        name=stubs[addr]
        r0=uc.reg_read(a.UC_ARM_REG_R0)
        if name=="say":
            msg=bytes(uc.mem_read(r0,64)).split(b"\0",1)[0].decode()
            calls.append(msg)
        elif name=="scratch":
            uc.mem_write(r0,struct.pack("<I",available))
            uc.reg_write(a.UC_ARM_REG_R0,scratch)
        elif name=="fl_read":
            r1=uc.reg_read(a.UC_ARM_REG_R1)
            n=uc.reg_read(a.UC_ARM_REG_R2)
            assert 0x100000<=r0<=0x200000-n
            reads+=1
            if corrupt=="read" and reads>450:
                uc.reg_write(a.UC_ARM_REG_R0,0xffffffff)
            else:
                uc.mem_write(r1,bytes(spi[r0-0x100000:r0-0x100000+n]))
                uc.reg_write(a.UC_ARM_REG_R0,0)
        else:raise AssertionError("Unexpected API call, including RF or flash write")
    for addr in stubs:m.hook_add(u.UC_HOOK_CODE,hook,begin=addr,end=addr)
    stack=0x2000f000
    m.mem_write(stack-2048,b"\xa5"*2048)
    top=(scratch+available)&~7
    m.mem_write(top-2048,b"\xa5"*2048)
    m.reg_write(a.UC_ARM_REG_R0,api)
    m.reg_write(a.UC_ARM_REG_SP,stack)
    m.reg_write(a.UC_ARM_REG_LR,stop|1)
    m.emu_start((base+entry)|1,stop,count=60_000_000)
    assert m.reg_read(a.UC_ARM_REG_PC)==stop,"instruction cap or unexpected exit"
    r=m.reg_read(a.UC_ARM_REG_R0)
    if r&0x80000000:r-=1<<32
    if r==26:
        # stage struct: tag_hi/tag_lo, 33 uint16_t words, then codec bytes.
        assert bytes(m.mem_read(scratch+74,156))==bits
    assert m.reg_read(a.UC_ARM_REG_SP)==stack
    painted=bytes(m.mem_read(stack-2048,2048))
    host_used=next((2048-i for i,b in enumerate(painted) if b!=0xa5),0)
    assert host_used<256
    painted=bytes(m.mem_read(top-2048,2048))
    used=next((2048-i for i,b in enumerate(painted) if b!=0xa5),0)
    if r==26:
        assert bytes(m.mem_read(top-2080,32))==b"\xa5"*32
    return r,calls,reads,used

@pytest.mark.parametrize("base",[0x20000110,0x20004110])
def test_actual_relocated_catalog_bytes(artifacts,base):
    code,entry,cb,deck,bits=artifacts
    assert entry==16 and k6mod.module_name(code)=="SOTTO TEST"
    r,log,reads,stack=emulate(artifacts,base)
    assert r==26 and log==[expected(bits)]
    assert reads>450 and stack<=1536
    print(f"module={len(code)} bytes, stack={stack}, SPI reads={reads}, {log[0]}")

@pytest.mark.parametrize("fault,room,rc",[("cb",17000,-10),("deck",17000,-10),
                                         ("read",17000,-12),(None,11776,-8),(None,14976-1040,-8)])
def test_fail_closed(artifacts,fault,room,rc):
    r,log,reads,stack=emulate(artifacts,0x20000110,room=room,corrupt=fault)
    assert r==rc and not any("dry FNV" in s for s in log)
    if room<15000:assert reads==0

@pytest.mark.parametrize("fault,rc",[(None,26),("dir-one",26),("dir-both",-10),("dir-overlap",-10),("deck",-10)])
def test_packed_deck_discovery(artifacts,fault,rc):
    r,log,reads,stack=emulate(artifacts,0x20000110,corrupt=fault,packed=True)
    assert r==rc
    if rc==26:assert log==[expected(artifacts[-1])]
    else:assert not any("dry FNV" in s for s in log)

def test_gp0_module_uses_dma_service_and_fits_expanded_arena(artifacts):
    from tools.k6_sotto_module import SOTTO_GP0_SCRATCH_REQUIRED
    source=(FIXED.parent/"k6/mod/sotto_gp0_irq_tx.c").read_text()
    assert "mic_stream(7,0,0)" in source
    assert "mic_stream(8,(uint8_t*)&s->mic,87260u)" in source
    assert "mic_stream(1,0,0)" in source
    assert "sotto_gp0_scratch_budget_check" in source
    code,entry=build(host_resources=True,gp0_irq_tx=True)
    assert entry==k6mod.bin_entry(code)
    available=14976-1040-len(code)-24
    assert available>=SOTTO_GP0_SCRATCH_REQUIRED
    assert available-SOTTO_GP0_SCRATCH_REQUIRED>=0

    # Emulate SOTTO GP0 in Cortex-M0 Unicorn on an API30 host where op8 returns -1
    # (matching physical build b6a3df0d360d3110), exercising the real in-module
    # GP0 DMA1 CH1 IRQ9 producer + Sotto-1200 encoder + continuous-PA FSK TX.
    import re
    u=pytest.importorskip("unicorn")
    from unicorn import arm_const as a
    _,_,cb,deck,_=artifacts
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    m.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_M0)
    m.mem_map(0x00000000,0x1000)
    m.mem_map(0x08000000,0x1000)
    m.mem_map(0x20000000,0x10000)
    m.mem_map(0x40010000,0x5000)
    m.mem_map(0x40020000,0x2000)
    m.mem_map(0xe000e000,0x1000)
    base=0x20001038
    m.mem_write(base,code)
    scratch=(base+len(code)+8+3)&~3
    m.mem_write(0x40010000,struct.pack("<I",3))
    m.mem_write(0x00000064,struct.pack("<I",0x08000501))
    m.mem_write(0x20000064,struct.pack("<I",0x08000501))
    stop=0x08000000
    isr_ret=0x08000004
    m.mem_write(stop,b"\x00\xbe")
    m.mem_write(isr_ret,b"\x70\x47")
    h=(FIXED.parent/"k6/k6_mod.h").read_text().split("typedef struct k6_api {")[1].split("} k6_api_t;")[0]
    names=re.findall(r"\(\*(\w+)\)\(",re.sub(r"/\*.*?\*/","",h,flags=re.S))
    names.insert(names.index("stage_packet"),"mb_version")
    stubs={}
    ptrs=[]
    for idx,name in enumerate(names):
        if name=="mb_version":
            ptrs.append(1)
        else:
            addr=0x08000100+4*idx
            m.mem_write(addr,b"\x70\x47")
            stubs[addr]=name
            ptrs.append(addr|1)
    api=0x2000d000
    m.mem_write(api,struct.pack("<HH",1,30)+struct.pack(f"<{len(ptrs)}I",*ptrs))
    fd_regs={0x00:0x4829,0x33:0x0100,0x34:0x0000}
    now_us=[1000]
    ptt=[1]
    tx_packets=[]
    fsk_inflight=[False]
    route_on=[False]
    tx_active=[False]
    half_idx=[0]
    pending_irqs=[0]

    def hook(uc,addr,size,data):
        name=stubs[addr]
        r0=uc.reg_read(a.UC_ARM_REG_R0)
        r1=uc.reg_read(a.UC_ARM_REG_R1)
        r2=uc.reg_read(a.UC_ARM_REG_R2)
        r3=uc.reg_read(a.UC_ARM_REG_R3)
        if name=="scratch":
            uc.mem_write(r0,struct.pack("<I",available))
            uc.reg_write(a.UC_ARM_REG_R0,scratch)
        elif name=="fd_read":
            uc.reg_write(a.UC_ARM_REG_R0,fd_regs.get(r0&0xff,0))
        elif name=="fd_write":
            fd_regs[r0&0xff]=r1&0xffff
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="resource_open":
            uc.reg_write(a.UC_ARM_REG_R0,4182 if r0==14 else 0xffffffff)
        elif name=="resource_read":
            src=deck[16:16+4182] if r0==1 else cb
            uc.mem_write(r2,bytes(src[r1:r1+r3]))
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="lcd_text":
            pass
        elif name=="lcd_flush":
            assert struct.unpack("<I",uc.mem_read(0x20000064,4))[0]==0x08000501
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="ticks":
            uc.reg_write(a.UC_ARM_REG_R0,(now_us[0]//100)&0xffff)
        elif name=="ms":
            now_us[0]+=1000
            uc.reg_write(a.UC_ARM_REG_R0,now_us[0]//1000)
        elif name=="delay_us":
            now_us[0]+=r0
            ccr=struct.unpack("<I",uc.mem_read(0x40020008,4))[0]
            if ccr&1:
                pending_irqs[0]=max(1,min(8,r0//90))
                uc.reg_write(a.UC_ARM_REG_PC,uc.reg_read(a.UC_ARM_REG_LR)|1)
                uc.emu_stop()
        elif name=="key_down":
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="tx_on":
            tx_active[0]=True
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="tx_off":
            tx_active[0]=False
            uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="mic_stream":
            if r0==3:
                if half_idx[0]>=250:
                    ptt[0]=0
                uc.reg_write(a.UC_ARM_REG_R0,ptt[0])
            elif r0==7:
                route_on[0]=True
                uc.reg_write(a.UC_ARM_REG_R0,0)
            elif r0==8:
                uc.reg_write(a.UC_ARM_REG_R0,0xffffffff)
            elif r0==1:
                route_on[0]=False
                uc.reg_write(a.UC_ARM_REG_R0,0)
            else:
                raise AssertionError(f"Unexpected mic_stream op {r0}")
        elif name=="fsk_async":
            if r0==0:
                assert r2==33 and not fsk_inflight[0]
                pkt=bytes(uc.mem_read(r1,66))
                assert pkt[-2:]==b"\x5a\xa5"
                tx_packets.append(pkt)
                fsk_inflight[0]=True
                uc.reg_write(a.UC_ARM_REG_R0,0)
            elif r0==1:
                assert fsk_inflight[0]
                fsk_inflight[0]=False
                uc.reg_write(a.UC_ARM_REG_R0,1)
            else:
                fsk_inflight[0]=False
                uc.reg_write(a.UC_ARM_REG_R0,0)
        elif name=="say":
            msg=bytes(uc.mem_read(r0,64)).split(b"\0",1)[0].decode()
            raise AssertionError(f"Unexpected error say: {msg}")
        else:
            raise AssertionError(f"Unexpected API call {name}")

    for addr in stubs:m.hook_add(u.UC_HOOK_CODE,hook,begin=addr,end=addr)
    stack_top=0x2000f000
    m.mem_write(stack_top-1152,b"\xa5"*1152)
    m.reg_write(a.UC_ARM_REG_R0,api)
    m.reg_write(a.UC_ARM_REG_SP,stack_top)
    m.reg_write(a.UC_ARM_REG_LR,stop|1)
    pc=(base+entry)|1
    while (pc&~1)!=stop:
        m.emu_start(pc,stop,count=10_000_000)
        pc=m.reg_read(a.UC_ARM_REG_PC)|1
        while pending_irqs[0]>0:
            pending_irqs[0]-=1
            vec=struct.unpack("<I",m.mem_read(0x20000064,4))[0]
            ccr=struct.unpack("<I",m.mem_read(0x40020008,4))[0]
            cmar=struct.unpack("<I",m.mem_read(0x40020014,4))[0]
            if not (ccr&1) or vec==0x08000501:
                break
            off=512 if (half_idx[0]&1) else 0
            for b in range(8):
                idx=half_idx[0]*8+b
                ones=48 if (idx%11)<5 else 16
                m.mem_write(cmar+off+b*64,bytes([2]*ones+[0]*(64-ones)))
            flag=2 if (half_idx[0]&1) else 4
            half_idx[0]+=1
            m.mem_write(0x40020000,struct.pack("<I",flag))
            saved=m.context_save()
            sp=m.reg_read(a.UC_ARM_REG_SP)
            try:
                m.reg_write(a.UC_ARM_REG_LR,isr_ret|1)
                m.emu_start(vec,isr_ret,count=20000)
                assert m.reg_read(a.UC_ARM_REG_SP)==sp
            finally:
                m.context_restore(saved)
    ret=m.reg_read(a.UC_ARM_REG_R0)
    assert ret>=1,f"Expected >=1 encoded superframes, got {ret}"
    assert len(tx_packets)==3 # BEGIN + VOICE + END
    assert not tx_active[0] and not route_on[0]
    assert fd_regs[0x33]==0x0100 and fd_regs[0x34]==0x0000
    assert struct.unpack("<I",m.mem_read(0x20000064,4))[0]==0x08000501
    assert struct.unpack("<I",m.mem_read(0x40020008,4))[0]==0
    painted=bytes(m.mem_read(stack_top-1152,1152))
    stack_used=next((1152-i for i,b in enumerate(painted) if b!=0xa5),0)
    assert stack_used<=1080,f"Module stack usage {stack_used} exceeded 1080/1152 bytes"
