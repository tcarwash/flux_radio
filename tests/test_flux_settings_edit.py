"""Execute the shared editor on native, M0 and M4 against old digit/T9 semantics."""
import ctypes as C
import random
import struct
import subprocess
from pathlib import Path
import pytest
from test_flux_settings import OLD_IDS,COMMON,BASE,STOP

KEYS=[" ",",.?1","ABCabc2","DEFdef3","GHIghi4","JKLjkl5","MNOmno6","PQRSpqrs7","TUVtuv8","WXYZwxyz9"]
NAMES=["Offse","BattCal","AprsCall","AprsDevName","AprsComment","AprsFreq","AprsLat","AprsLon"]
WIDTH=[7,3,6,6,16,6,6,7]
DOT=[3,1,0,0,0,3,2,3]

class Old:
    """Independent model of DigitInput, NameEdit and old specialized dispatch."""
    def __init__(self,k,initial,negative):
        self.k=k;self.n=WIDTH[k-1];self.text=3<=k<=5
        self.buf=[0]*self.n;self.digits=[];self.cur=0;self.p=None;self.t=0
        self.neg=bool(negative and k>=7)
        if self.text:
            init=initial.split(b'\0')[0][:self.n]
            self.buf[:len(init)]=init;self.cur=len(init)
    def final(self):
        if self.p is not None:self.cur=min(self.cur+1,self.n);self.p=None
    def tick(self):
        if self.p is not None:
            self.t+=1
            if self.t>=60:self.final()
    def key(self,k):
        if not self.text:
            if k<=9:
                if len(self.digits)<self.n:self.digits.append(k)
                if self.k<7 and len(self.digits)==self.n:return 1
            elif k==12:return 1
            elif k==13:
                if not self.digits:return 2
                self.digits.pop()
            elif k==14 and self.k>=7:self.neg=not self.neg
            return 0
        if k<=9:
            table=KEYS[k]
            if self.p is not None and self.p[0]==k:
                i=(self.p[1]+1)%len(table);self.buf[self.cur]=ord(table[i]);self.p=k,i
            else:
                self.final()
                if self.cur<self.n:
                    self.buf.insert(self.cur,ord(table[0]));self.buf.pop();self.p=k,0
            self.t=0
        elif k==12:self.final();return 1
        elif k==13:
            if not any(self.buf):return 2
            self.final()
            if self.cur:self.buf.pop(self.cur-1);self.buf.append(0);self.cur-=1
        elif k==10:self.final();self.cur=max(0,self.cur-1)
        elif k==11:self.final();self.cur=min(self.cur+1,max((i+1 for i,b in enumerate(self.buf) if b),default=0))
        return 0
    def display(self):
        if self.text:return bytes(32 if b in (0,255) else b for b in self.buf)
        chars=''.join(str(d) for d in self.digits).ljust(self.n,'-');dot=DOT[self.k-1]
        chars=chars[:dot]+'.'+chars[dot:]
        if self.k==7:chars+='S' if self.neg else 'N'
        if self.k==8:chars+='W' if self.neg else 'E'
        return chars.encode()
    def value(self):return 0 if self.text else int(''.join(map(str,self.digits)).ljust(self.n,'0'))
    def output(self):
        data=bytes(self.buf).split(b'\0')[0]
        return (data.upper() if self.k==3 else data).ljust(self.n+1,b'\0')

@pytest.fixture(scope="module",params=["native","cortex-m0","cortex-m4"])
def editor(request,tmp_path_factory):
    d=tmp_path_factory.mktemp("edit-"+request.param);src=[COMMON/"flux_settings.c",COMMON/"flux_settings_edit.c"]
    if request.param=="native":
        so=d/"edit.so";subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-shared","-fPIC",*map(str,src),"-o",str(so)],check=True)
        lib=C.CDLL(str(so));mem=C.create_string_buffer(128);state=C.addressof(mem)+16;output=state+40;initial=state+80;P=C.c_void_p;U=C.c_uint32
        for name,args,result in [("begin",[P,U,P,U,U],None),("event",[P,U],U),("tick",[P],None),("display",[P,P],U),("text",[P,P,U],None),("value",[P],U)]:
            f=getattr(lib,"flux_edit_"+name);f.argtypes=args;f.restype=result
        # Keep native storage alive for the entire lifetime of the fixture.
        # Capturing only its integer address leaves a dangling ctypes pointer.
        def call(name,*args,_backing=mem):return getattr(lib,"flux_edit_"+name)(state,*args)
        def write(a,b):C.memmove(a,b,len(b))
        def read(a,n):return C.string_at(a,n)
    else:
        import unicorn as u
        from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
        cpu=request.param;objs=[]
        # Minimal compiler-generated zeroing helpers, not an editor implementation.
        shim=d/"shim.c";shim.write_text("void __aeabi_memclr(void*p,unsigned n){volatile unsigned char*b=p;while(n--)*b++=0;} void __aeabi_memclr4(void*p,unsigned n){__aeabi_memclr(p,n);} void __aeabi_memclr8(void*p,unsigned n){__aeabi_memclr(p,n);}")
        for j,s in enumerate(src+[shim]):
            o=d/f"{j}.o";objs.append(str(o));subprocess.run(["clang","--target=thumbv6m-none-eabi" if cpu=="cortex-m0" else "--target=thumbv7em-none-eabi",f"-mcpu={cpu}","-mthumb","-Oz","-ffreestanding","-fno-builtin","-Wall","-Wextra","-Werror","-c",str(s),"-o",str(o)],check=True)
        elf=d/"edit.elf";binary=d/"edit.bin";subprocess.run(["ld.lld",f"-Ttext={BASE:#x}","-e","flux_edit_event","-o",str(elf),*objs],check=True);subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(binary)],check=True)
        syms={l.split()[-1]:int(l.split()[0],16) for l in subprocess.check_output(["llvm-nm",str(elf)],text=True).splitlines() if len(l.split())==3 and l.split()[1] in ("T","t")}
        m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS);m.mem_map(0x08000000,0x40000);m.mem_write(BASE,binary.read_bytes());m.mem_map(0x20000000,0x8000)
        state=0x20001010;output=state+40;initial=state+80
        def call(name,*args):
            regs=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
            args=(state,*args);sp=0x20007ff0
            for r,v in zip(regs,args):m.reg_write(r,v&0xffffffff)
            if len(args)>4:m.mem_write(sp,struct.pack("<I",args[4]))
            m.reg_write(UC_ARM_REG_SP,sp);m.reg_write(UC_ARM_REG_LR,STOP|1);m.emu_start(syms["flux_edit_"+name]|1,STOP,count=5000);assert m.reg_read(UC_ARM_REG_PC)==STOP
            return m.reg_read(UC_ARM_REG_R0)
        def write(a,b):m.mem_write(a,b)
        def read(a,n):return bytes(m.mem_read(a,n))
    def begin(id,src,neg):
        write(state-16,b'\xa5'*16);write(state+24,b'\x5a'*16);write(initial,src)
        call("begin",id,initial,len(src),neg)
    def snapshot():
        b=read(state,24);assert read(state-16,16)==b'\xa5'*16 and read(state+24,16)==b'\x5a'*16
        write(output,b'\x99'*18);n=call("display",output);assert n<=16 and read(output+n,18-n)==b'\x99'*(18-n)
        return b,read(output,n),call("value")
    def text(n):
        write(output,b'\x99'*18);call("text",output,n);assert read(output+n,18-n)==b'\x99'*(18-n)
        return read(output,n)
    return begin,call,snapshot,text

@pytest.mark.parametrize("kind",range(1,9))
def test_editor_sequences(editor,kind):
    begin,call,snapshot,text=editor
    rng=random.Random(1234+kind)
    for initial in (b"",b"ab\xffC\x00Z",b"0123456789ABCDEF"):
        for neg in (0,1):
            # Dedicated directed sequences plus reproducible random edit paths.
            sequences=[[12],[13],[2,2,2,3,10,13,11,12],[1,2,3,4,5,6,7,8,9,0,14,12],[2]+[99]*59+[2]+[99]*60+[3,12]]
            sequences += [[rng.choice([*range(16),99]) for _ in range(35)]+[12] for _ in range(12)]
            for seq in sequences:
                begin(OLD_IDS.index(NAMES[kind-1]),initial,neg);old=Old(kind,initial,neg)
                for key in seq:
                    if key==99:call("tick");old.tick();a=b=0
                    else:a=call("event",key);b=old.key(key)
                    assert a==b
                    state,shown,val=snapshot();assert shown==old.display() and val==old.value()
                    assert state[19]==old.cur and bool(state[23])==old.neg
                    assert state[18]==len(old.digits)
                    if old.text:assert text(old.n+1)==old.output()
                    if a:break

def test_non_editor_ids(editor):
    begin,call,snapshot,_=editor
    for id in (0,43,44,45,58,0xffffffff):
        begin(id,b"SECRET",1);s,display,v=snapshot()
        assert s[16]==0 and display==b"" and v==0 and call("event",2)==2
