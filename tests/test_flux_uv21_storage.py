"""Offline proof: exact shared KUL2 allocator at relocated UV-21 address."""
import ctypes as C
import subprocess
from pathlib import Path
import pytest
from test_k6_user_store import Nor, Dir, Flash, READ, PROG, ERASE
from flux_uv21_storage_plan import BASE,END,NOR_BYTES,inspect
from k6_user_store_migrate import objects

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def uvlib(tmp_path_factory):
    p=tmp_path_factory.mktemp('uv21-storage')
    shim=p/'adapter.c'
    shim.write_text('''
#include "flux_uv21_storage_layout.h"
#include "user_store.h"
int bounds(uint32_t a,uint32_t n){return flux_uv21_store_contains(a,n);}
unsigned base(void){return KU_BASE;}
''')
    out=p/'store.so'
    subprocess.run(['cc','-shared','-fPIC','-O2',
        '-I'+str(ROOT/'radios/uv21-reference'),
        '-I'+str(ROOT/'radios/uv21-reference/shared/c/k6'),'-DKU_BASE=0x160000u',
        str(shim),str(ROOT/'radios/uv21-reference/shared/c/k6/user_store.c'),'-o',str(out)],check=True)
    l=C.CDLL(str(out))
    l.ku_put.argtypes=[C.POINTER(Dir),C.POINTER(Flash),C.c_uint,C.c_char_p,C.c_uint]
    l.bounds.argtypes=[C.c_uint32,C.c_uint32]
    return l

class FullNor(Nor):
    """Full physical chip plus hard guard around the proposed user partition."""
    def __init__(self,l,raw):
        self.lib=l;self.data=bytearray(raw);self.dir=Dir();self.ops=0;self.limit=None
        def read(a,p,n):
            if not l.bounds(a,n):return -1
            C.memmove(p,bytes(self.data[a:a+n]),n);return 0
        def prog(a,p,n):
            if not l.bounds(a,n) or a//256!=(a+n-1)//256:return -1
            self.ops+=1;b=C.string_at(p,n)
            if self.limit is not None and self.ops>=self.limit:
                if self.ops==self.limit:
                    for i,v in enumerate(b[:max(1,n//2)]):self.data[a+i]&=v
                return -1
            for i,v in enumerate(b):self.data[a+i]&=v
            return 0
        def erase(a):
            if not l.bounds(a,4096) or a%4096:return -1
            self.ops+=1
            if self.limit is not None and self.ops>=self.limit:return -1
            self.data[a:a+4096]=b'\xff'*4096;return 0
        self.flash=Flash(READ(read),PROG(prog),ERASE(erase))
    def get(self,id):
        a=C.c_uint32();n=C.c_uint()
        r=self.lib.ku_lookup(C.byref(self.dir),id,C.byref(a),C.byref(n))
        return None if r else bytes(self.data[a.value:a.value+n.value])

def blank():
    # Deliberately occupied bytes outside proposed store, including calibration.
    return b'\x37'*BASE+b'\xff'*(END-BASE)+b'\x92'*(NOR_BYTES-END)

def test_layout_and_snapshot_gate(uvlib):
    assert uvlib.base()==BASE
    for a,n,ok in [(BASE,1,1),(END-1,1,1),(BASE,END-BASE,1),
                   (BASE-1,1,0),(END,1,0),(BASE,0,0),(END-1,2,0),
                   (0xffffffff,2,0),(BASE,0xffffffff,0)]:
        assert uvlib.bounds(a,n)==ok
    raw=blank()
    r=inspect(raw);assert r['archived_region_erased'] and not r['physical_write_allowed']
    changed=bytearray(raw);changed[BASE+4096]=0
    assert inspect(changed)['occupied_sectors']==[BASE+4096]
    with pytest.raises(ValueError):inspect(raw[:-1])

def test_shared_format_and_high_ids(uvlib):
    raw=blank();m=FullNor(uvlib,raw)
    assert m.call('open')<0 and m.call('format')==0
    values={32:b'module',100:b'x'*8193,254:b'theme'}
    for i,b in values.items():assert m.put(i,b)==0
    assert m.call('open')==0
    for i,b in values.items():assert m.get(i)==b
    assert objects(bytes(m.data[BASE:END]))==values
    assert bytes(m.data[:BASE])==raw[:BASE] and bytes(m.data[END:])==raw[END:]

def test_interrupted_replacement_protects_factory(uvlib):
    m=FullNor(uvlib,blank());assert m.call('format')==0
    assert m.put(253,b'a'*3000)==0 and m.put(254,b'other')==0
    old=bytes(m.data);p=FullNor(uvlib,old);assert p.call('open')==0
    assert p.put(253,b'b'*6000)==0
    for cut in range(1,p.ops+1):
        n=FullNor(uvlib,old);assert n.call('open')==0
        n.limit=cut;n.put(253,b'b'*6000)
        r=FullNor(uvlib,n.data);assert r.call('open')==0
        assert r.get(253) in (b'a'*3000,b'b'*6000) and r.get(254)==b'other'
        assert bytes(r.data[:BASE])==old[:BASE] and bytes(r.data[END:])==old[END:]


def test_addition_review_and_power_cut_resume(uvlib):
    from flux_uv21_storage_plan import review_additions
    from flux_uv21_library import build_bank
    # Synthetic existing objects include an opaque and a Designer asset.
    original={7:b"opaque",254:b"FPA1"+bytes(16)}
    additions={32:b"module"*700,100:b"another module"*100}
    oldbank,_=build_bank(original)
    snapshot=blank()[:BASE]+oldbank+blank()[END:]
    candidate,_=build_bank({**original,**additions})
    r=review_additions(snapshot,candidate)
    assert r["preserved_ids"]==[7,254] and r["added_ids"]==[32,100]
    assert len(r["sector_evidence"])==128
    assert not r["physical_write_allowed"] and not r["transaction_verified"]
    assert r["requires_fresh_live_readback"]
    for invalid in ({**additions}, {**original,7:b"changed",**additions}):
        with pytest.raises(ValueError):
            review_additions(snapshot,build_bank(invalid)[0])
    damaged=bytearray(snapshot);damaged[BASE:BASE+4]=b"BAD!";damaged[BASE+4096:BASE+4100]=b"BAD!"
    with pytest.raises(ValueError):
        review_additions(damaged,candidate)
    # Never write a compacted candidate wholesale. Exercise the actual
    # incremental allocator through every simulated program/erase cut.
    def install(n):
        for id,blob in additions.items():
            existing=n.get(id)
            if existing is not None:
                assert existing==blob
                continue
            if n.put(id,blob):return False
        return True
    complete=FullNor(uvlib,snapshot);assert complete.call('open')==0
    assert install(complete)
    for cut in range(1,complete.ops+1):
        interrupted=FullNor(uvlib,snapshot);assert interrupted.call('open')==0
        interrupted.limit=cut;install(interrupted)
        reboot=FullNor(uvlib,interrupted.data);assert reboot.call('open')==0
        for id,blob in original.items():assert reboot.get(id)==blob
        for id,blob in additions.items():assert reboot.get(id) in (None,blob)
        assert install(reboot)
        assert objects(bytes(reboot.data[BASE:END]))=={**original,**additions}
        assert bytes(reboot.data[:BASE])==snapshot[:BASE]
        assert bytes(reboot.data[END:])==snapshot[END:]
    print(f"{complete.ops} modeled cut points recovered")

def test_compiled_readonly_storage_uart():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,re,zlib,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until
from test_uv21_mod import send
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
b=board.UV21Board(p.read_bytes(),syms)
b.nor_mem[0x160000:0x161000]=bytes(range(256))*16
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
pat=r'fs status build=flux-[0-9a-f]{8} base=160000 end=1e0000 readonly=1 stk=[0-9a-f]{4}'
got,_=send(b,'fs ?',pat)
assert sys.argv[2] in got,got
start=len(b.nor_ops)
for cmd in ('fs crc 15f000','fs crc 160001','fs crc 1e0000','fs crc 16000x','fs erase 160000'):
    assert send(b,cmd,r'fs bad range')[0]=='fs bad range'
assert len(b.nor_ops)==start
for a in (0x160000,0x1df000):
    got,_=send(b,f'fs crc {a:06x}',r'fs crc addr=[0-9a-f]{6} crc=[0-9a-f]{8} used=\d+ stk=[0-9a-f]{4}',5)
    print(got,flush=True)
    data=old[a:a+4096]
    assert f'addr={a:06x} crc={zlib.crc32(data):08x} used={sum(v!=255 for v in data)}' in got,got
    assert int(got.split('stk=')[1],16)>=1024,got
assert bytes(b.nor_mem)==old
assert all(c==3 and 0x160000<=a<0x1e0000 for c,a in b.nor_ops[start:])
assert not any(v&0x00f0 and v&0x000e for r,v in b.tx_watch if r==0x30)
assert send(b,'um ?',r'um abi=\S+ room=\S+')[0]=='um abi=2 room=3000'
"""
    subprocess.run([sys.executable,'-c',script,r['image'],r['build_id']],cwd=source,check=True,timeout=60)


def test_compiled_uart_poll_fallback_and_remote_reset():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
from test_uv21_port import KDH_42
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
b=board.UV21Board(p.read_bytes(),syms)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
# Stage bytes in the peripheral without invoking the interrupt handler.
b.rx=list(b'um ?\n')
m,out=until(b,r'um abi=2 room=3000',3)
assert m,out[-500:]
assert send(b,'fs ?',r'fs status build=flux-[0-9a-f]{8}')[0].startswith('fs status')
# Reject truncated and corrupted reset sequences, then accept exactly one.
b.serial_in(KDH_42[:4]);assert not b.reset_requested
b.serial_in(b'\x55'+KDH_42[5:]);assert not b.reset_requested
# Framing/noise status is modeled by a None byte. A corrupted sequence
# must not complete an earlier partial reset frame.
b.serial_in(KDH_42[:4]);b.rx=[None]+list(KDH_42[4:])
wait(b,.2);assert not b.reset_requested and not b.rx
b.rx=list(KDH_42)
for i in range(100):
    b.step(100000)
    if b.reset_requested:break
assert b.reset_requested
print('foreground UART fallback handled query and full KDH reset',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image']],cwd=source,check=True,timeout=60)


def test_compiled_persistent_module_library():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,subprocess,re
from pathlib import Path
from sim.uv21 import board
from modem import picmod
from test_uv21_surf import until
from test_uv21_mod import send,upload,uv21mod
sys.path.insert(0,sys.argv[2])
from flux_uv21_library import envelope,build_bank
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
key=board.KEY
code=b'\x2a\x20\x70\x47'
def image(id,**kw):
    return picmod.signed_image(code,0,kw.pop('serial',1),kw.pop('key',key),kw.pop('magic',b'U2M'),level=kw.pop('level',1),flags=kw.pop('flags',1),slot=id,**kw)
bad=bytearray(image(101));bad[-1]^=1
for id in (32,100,253):
    assert envelope(code,0,1,key,id)==image(id)
objects={32:envelope(code,0,1,key,32),100:envelope(code,0,1,key,100),101:bytes(bad),102:image(103),103:image(103,flags=0),
         104:image(104,magic=b'K6M'),105:image(105,level=4),106:image(106,key=b'X'*16),
         107:b'opaque',108:image(108)+b'junk',253:envelope(code,0,1,key,253),254:b'K6T'+bytes(40)}
bank,_=build_bank(objects)
b=board.UV21Board(picmod.key_image(p.read_bytes(),key),syms)
b.nor_mem[0x160000:0x1e0000]=bank
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
got,out=send(b,'fs list',r'fs list count=\d+',5)
assert got=='fs list count=12',out
assert 'fs object id=20 len=28 kind=module' in out
assert 'fs object id=fe len=43 kind=theme' in out
assert 'fs object id=6b len=6 kind=opaque' in out
# Persistent repeat execution does not modify transient replay protection.
for id in (32,100,253,32):
    got,out=send(b,f'fs run {id:02x}',r'um end [0-9a-f]{8}',5)
    assert got=='um end 0000002a',out
    m=re.search(r'um stk=([0-9a-f]+)',out)
    assert m and int(m.group(1),16)>=1024,out
    print(f'object {id}: {got}, stack spare {int(m.group(1),16)}',flush=True)
for id in (101,102,103,104,105,106,107,108,254):
    got,out=send(b,f'fs run {id:02x}',r'fs bad (auth|length)',4)
    assert 'um end ' not in out
assert send(b,'fs run ff',r'fs bad id')[0]=='fs bad id'
assert send(b,'fs run 00',r'fs bad empty',4)[0]=='fs bad empty'
# Still accept a fresh ordinary RAM upload after stored-module executions.
assert upload(b,uv21mod.image(code,0,1,key))[0]==42
assert bytes(b.nor_mem)==old
assert all(c==3 for c,a in b.nor_ops)
assert not any(v&0x00f0 and v&0x000e for r,v in b.tx_watch if r==0x30)
# Both directory copies corrupted; no executable load.
b.nor_mem[0x160000]=0;b.nor_mem[0x161000]=0
assert send(b,'fs run 20',r'fs bad directory',4)[0]=='fs bad directory'
print('persistent execution, repeat launch, auth refusal and unchanged NOR verified',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image'],str(ROOT/'tools')],cwd=source,check=True,timeout=90)


def test_offline_library_packaging():
    from flux_uv21_library import envelope,build_bank
    from k6_user_store_migrate import objects
    key=bytes(range(16))
    code=b'\x2a\x20\x70\x47'
    blob=envelope(code,0,1,key,254)
    assert blob[:4]==b'U2M\x01' and blob[12:16]==bytes([1,1,0,254])
    assert len(blob)==28
    entries={254:blob,7:b'opaque'}
    bank,manifest=build_bank(entries)
    assert len(bank)==512*1024 and objects(bank)==entries
    for kwargs in ({'id':255},{'id':-1},{'level':3},{'serial':0},{'entry':1},{'entry':4},{'key':b'bad'}):
        with pytest.raises(ValueError):
            envelope(**dict(dict(code=code,entry=0,serial=1,key=key,id=254),**kwargs))


def test_compiled_catalog_view():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from modem import picmod
from test_uv21_surf import until,wait
from test_uv21_mod import send
sys.path.insert(0,sys.argv[2])
from flux_uv21_library import envelope,build_bank,named_code
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
ids=[0,17,32,50,72,100,120,150,190,253,254]
# Public emulator-only fixture, not a physical signing key.
entries={i:envelope(b'\x2a\x20\x70\x47',0,1,board.KEY,i) for i in ids}
code,entry=named_code(b'\x2a\x20\x70\x47',0,'RX STATUS')
entries[17]=envelope(code,entry,1,board.KEY,17)
code,entry=named_code(b'\x2a\x20\x70\x47',0,'BAD SIGN')
entries[32]=envelope(code,entry,1,board.KEY,32)
# Malformed name must fall back to MODULE even with a valid signature.
entries[50]=envelope(b'K6NM'+b'BAD!'+bytes(8)+b'\x2a\x20\x70\x47',16,1,board.KEY,50)
bad=bytearray(entries[32]);bad[-1]^=1;entries[32]=bytes(bad)
entries[9]=b'opaque';entries[15]=b'K6T'+bytes(40);entries[16]=entries[17]
bank,_=build_bank(entries)
def boot(bank=None):
    b=board.UV21Board(picmod.key_image(p.read_bytes(),board.KEY),syms)
    if bank is not None:b.nor_mem[0x160000:0x1e0000]=bank
    old=bytes(b.nor_mem)
    assert 'boot done' in b.run(until='boot done',limit=300000000)
    assert until(b,'flux home',5)[0]
    wait(b,.5)
    return b,old
def enter(b,expected):
    for _ in range(2):
        b.tap('DOWN',.15);wait(b,.5)
    b.tap('MENU',.15)
    assert until(b,'flux device',4)[0]
    wait(b,.3)
    b.tap('MENU',.15)
    m,out=until(b,expected,5)
    assert m,out[-800:]
    wait(b,.2)
b,old=boot(bank)
enter(b,r'flux catalog valid=1 count=11')
assert b.lfb[24][120]==0x24af
# Directory (1040 bytes), IDs (126 bytes), followed by 12-byte labels.
names=syms['arena64']+1040+126
def label(i):return bytes(b.mu.mem_read(names+12*i,12)).split(b'\0')[0]
assert label(0)==b'' and label(1)==b'RX STATUS'
assert label(2)==b'BAD SIGN' and label(3)==b''

for id in (254,0,17,32):
    b.tap('UP' if id==254 else 'DOWN',.15)
    m,out=until(b,rf'flux catalog selected id={id}(?:\r?\n)',4)
    assert m,out[-600:]
    wait(b,.3)
assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
# The plausible but corrupted object must be refused by the real loader.
b.tap('MENU',.15)
m,out=until(b,r'flux catalog resumed result=2 id=32',8)
assert m and 'fs bad auth' in out and 'um end ' not in out,out[-1000:]
wait(b,.3)
b.tap('UP',.15)
assert until(b,r'flux catalog selected id=17',4)[0]
wait(b,.3)
b.tap('MENU',.15)
m,out=until(b,r'flux catalog resumed result=1 id=17',8)
assert m and 'um end 0000002a' in out,out[-1000:]
assert label(1)==b'RX STATUS'
wait(b,.3)
# Repeated execution of a persistent signed object remains valid.
b.tap('MENU',.15)
m,out=until(b,r'flux catalog resumed result=1 id=17',8)
assert m and out.count('um end 0000002a')==1,out[-1000:]
wait(b,.3)
b.tap('EXIT',.15)
assert until(b,'flux catalog exit',4)[0]
wait(b,.3)
b.tap('EXIT',.15);wait(b,.4)
assert b.lfb[5][120]==0x24af
assert bytes(b.nor_mem)==old
assert all(c==3 for c,a in b.nor_ops)
print('sparse catalog navigation, auth rejection, repeat launch, restored selection and unchanged NOR passed',flush=True)
b,old=boot()
enter(b,r'flux catalog valid=0 count=0')
b.tap('MENU',.15);wait(b,.4)
assert bytes(b.nor_mem)==old
b.tap('EXIT',.15);assert until(b,'flux catalog exit',4)[0]
print('unformatted catalog safely displayed',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image'],str(ROOT/'tools')],cwd=source,check=True,timeout=90)


def test_compiled_shared_settings_menu():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
b=board.UV21Board(p.read_bytes(),syms)
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.5)
def tap(k):
    b.tap(k,.15);wait(b,.5)
# Actual launcher: Settings -> RADIO, with shared stable group IDs.
tap('MENU')
b.tap('MENU',.15);assert until(b,'flux settings',4)[0];wait(b,.4)
b.tap('MENU',.15);assert until(b,r'flux settings group id=0',4)[0];wait(b,.4)
# SQL first, step second. Cancel an edit, then commit exactly one increment.
tap('MENU');tap('UP')
b.tap('MENU',.15);assert until(b,r'flux setting id=0 value=2',4)[0];wait(b,.4)
tap('DOWN');tap('MENU');tap('UP');tap('EXIT')
tap('MENU');tap('UP')
b.tap('MENU',.15);assert until(b,r'flux setting id=1 value=1',4)[0];wait(b,.4)
# Return to group root, choose DISP. ABR then Theme.
tap('EXIT');tap('DOWN')
b.tap('MENU',.15);assert until(b,r'flux settings group id=2',4)[0];wait(b,.4)
tap('MENU');tap('0');tap('UP')
b.tap('MENU',.15);assert until(b,r'flux setting id=5 value=1',4)[0];wait(b,.4)
assert int.from_bytes(b.mu.mem_read(syms['surf_backlight_time'],4),'little')==6
tap('DOWN');tap('MENU');tap('UP')
b.tap('MENU',.15);assert until(b,r'flux setting id=25 value=1',4)[0];wait(b,.4)
assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
# Return from item list to groups, then launcher and home.
tap('EXIT');tap('EXIT');tap('EXIT')
assert bytes(b.nor_mem)==old
assert all(c==3 for c,a in b.nor_ops)
assert not any(v&0x00f0 and v&0x000e for r,v in b.tx_watch if r==0x30)
print('shared settings reducer: keypad edit/cancel/commit and unchanged NOR passed',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image']],cwd=source,check=True,timeout=90)


def test_compiled_memory_browser_and_vfo_recall():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
sys.path.insert(0,sys.argv[2])
from flux_uv21_library import build_bank
from flux_rx_memories import project
from k6_memories import channel
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
rows=[channel('WX',162.550,'off'),channel('CALL',146.520,'off'),channel('LOCAL',446.000,'off')]
pack,receipt=project(rows,'uv21-v006')
assert len(receipt['admitted'])==3
bad=bytearray(pack);bad[-1]^=1
def boot(entries):
    bank,_=build_bank(entries)
    b=board.UV21Board(p.read_bytes(),syms)
    b.nor_mem[0x160000:0x1e0000]=bank
    old=bytes(b.nor_mem)
    assert 'boot done' in b.run(until='boot done',limit=300000000)
    assert until(b,'flux home',5)[0]
    wait(b,.5)
    return b,old
def tap(b,k):
    b.tap(k,.15);wait(b,.5)
def enter(b,valid,count,from_home=True):
    if from_home:
        tap(b,'DOWN');tap(b,'DOWN')
        b.tap('MENU',.15)
        assert until(b,'flux device',4)[0]
        wait(b,.4)
    b.tap('1',.15)
    m,out=until(b,rf'flux memories valid={valid} count={count}',5)
    assert m,out[-700:]
    wait(b,.3)
def unchanged(b,old):
    assert bytes(b.nor_mem)==old
    assert all(c==3 for c,a in b.nor_ops)
    assert not any(v&0x00f0 and v&0x000e for r,v in b.tx_watch if r==0x30)
b,old=boot({0:b'opaque',254:pack})
enter(b,1,3)
assert b.lfb[34][120]==0x24af
assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
b.tap('UP',.15)
assert until(b,r'flux memory selected index=2',4)[0]
wait(b,.4)
b.tap('MENU',.15)
m,out=until(b,r'flux memory recall index=2 slot=0 hz=1a956b80',4)
assert m,out[-700:]
wait(b,.4)
assert b.tuned_hz()==446000000
tap(b,'AB');assert b.tuned_hz()==146520000
# Recall on B, leaving A untouched. Home selected row remains Device Info.
b.tap('MENU',.15);assert until(b,'flux device',4)[0];wait(b,.4)
enter(b,1,3,False)
b.tap('MENU',.15)
m,out=until(b,r'flux memory recall index=0 slot=1 hz=09b050f0',4)
assert m,out[-700:]
wait(b,.4)
assert b.tuned_hz()==162550000
tap(b,'AB');assert b.tuned_hz()==446000000
unchanged(b,old)
# The first FRM1 object is damaged: do not silently pick another pack.
b,old=boot({32:bytes(bad),254:pack})
initial=b.tuned_hz()
enter(b,0,0)
tap(b,'MENU');assert b.tuned_hz()==initial
tap(b,'EXIT');tap(b,'EXIT')
unchanged(b,old)
print('read-only memory browser, active-VFO recall and corrupted-pack refusal passed',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image'],str(ROOT/'tools')],cwd=source,check=True,timeout=100)


def test_compiled_station_snapshot_restore():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get('FLUX_UV21_REFERENCE')
    if not source:pytest.skip('set FLUX_UV21_REFERENCE to pinned upstream')
    r=uv.build(source)
    assert r['flash_bytes']<57000 and r['ram_remaining_bytes']>=2048
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
sys.path.insert(0,sys.argv[2])
from flux_uv21_library import build_bank
from flux_station_snapshot import encode
p=Path(sys.argv[1])
syms={l.split()[2]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(l.split())==3}
snapshot=encode(dict(vfo_a_hz=446000000,vfo_b_hz=162550000,
                     step_hz=10000,active=1,light_seconds=30),'uv21-v006')
bad=bytearray(snapshot);bad[-1]^=1
def boot(entries):
    bank,_=build_bank(entries)
    b=board.UV21Board(p.read_bytes(),syms)
    b.nor_mem[0x160000:0x1e0000]=bank
    old=bytes(b.nor_mem)
    assert 'boot done' in b.run(until='boot done',limit=300000000)
    assert until(b,'flux home',5)[0]
    wait(b,.5)
    return b,old
def tap(b,k):
    b.tap(k,.15);wait(b,.5)
def enter(b,valid,home=True):
    if home:
        tap(b,'MENU');tap(b,'UP') # last launcher row, SNAPSHOTS
    b.tap('MENU',.15)
    m,out=until(b,rf'flux snapshot valid={valid}',4)
    assert m,out[-700:]
    wait(b,.3)
def unchanged(b,old):
    assert bytes(b.nor_mem)==old
    assert all(c==3 for c,a in b.nor_ops)
    assert not any(v&0x00f0 and v&0x000e for r,v in b.tx_watch if r==0x30)
b,old=boot({254:snapshot})
initial=b.tuned_hz()
enter(b,1)
assert b.tuned_hz()==initial
assert b.lfb[50][120]==0x24af
tap(b,'EXIT')
assert b.tuned_hz()==initial
enter(b,1,False)
assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
b.tap('MENU',.15)
m,out=until(b,r'flux snapshot applied slot=1 hz=09b050f0 step=10000 light=30',4)
assert m,out[-700:]
wait(b,.4)
assert b.tuned_hz()==162550000
tap(b,'AB');assert b.tuned_hz()==446000000
unchanged(b,old)
alternate=encode(dict(vfo_a_hz=145000000,vfo_b_hz=446000000,
                      step_hz=5000,active=0,light_seconds=None),'uv21-v006')
b,old=boot({32:bytes(bad),100:alternate,254:snapshot})
initial=b.tuned_hz()
enter(b,1)
b.tap('UP',.15);assert until(b,r'flux snapshot selected id=254',4)[0]
wait(b,.4)
b.tap('DOWN',.15);assert until(b,r'flux snapshot selected id=100',4)[0]
wait(b,.4)
assert b.tuned_hz()==initial
b.tap('MENU',.15)
assert until(b,r'flux snapshot applied slot=0 hz=08a48640 step=5000',4)[0]
wait(b,.4)
assert b.tuned_hz()==145000000
unchanged(b,old)
b,old=boot({32:bytes(bad)})
initial=b.tuned_hz()
enter(b,0)
tap(b,'MENU');assert b.tuned_hz()==initial
tap(b,'EXIT');tap(b,'EXIT')
unchanged(b,old)
print('snapshot preview, cancel, apply, both VFOs, invalid CRC refusal, read-only NOR passed',flush=True)
"""
    subprocess.run([sys.executable,'-c',script,r['image'],str(ROOT/'tools')],cwd=source,check=True,timeout=100)
