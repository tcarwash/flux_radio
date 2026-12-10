"""Native and actual M0/M4 execution against the previous K6 menu policy."""
import ctypes as C
import os,re,struct,subprocess,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];COMMON=ROOT/'c/common';sys.path.insert(0,str(ROOT/'tools'))
from flux_settings_schema import load, c_header, POLICIES, EDITORS
from k6_settings_page import NAMES
D=load();ITEMS=D['items'];BASE=0x08002000;STOP=0x08001000;DATA=0x20001000
# Independent prior setting match, not calculated from the descriptor.
OLD_IDS='Sql Step Tot Tdr Save Abr BusyLock TxForbid Wn TxPr RxCts TxCts Sftd Offse Beep ActionBeep AutoLk Vox VoxLv VoxDly Scrm Rtone Tail Rptrl Contrast Theme Roge ScanMd Rit ChDisp AniTx AniCall Side1Short Side1Long Side2Short Side2Long BandShort BandLong BkIn BootMode BootSnd BattCal FLock Info ChipId Reset AprsCall AprsFreq AprsLat AprsLon AprsPath AprsDevInfo AprsDevName AprsBatVolt AprsComment AprsSsid AprsSymbol AprsPower'.split()
CLAMP={'Sql':(0,9),'Tot':(0,12),'Sftd':(0,2),'VoxDly':(0,15),'Rptrl':(0,10),'BootMode':(0,3),'Roge':(0,2),'Scrm':(0,3),'AutoLk':(0,3),'VoxLv':(1,9),'Rtone':(0,3),'Contrast':(0,4),'ScanMd':(0,2),'Rit':(-127,127),'Save':(0,4),'Abr':(0,4),'ChDisp':(0,2),'AprsPath':(0,3),'AprsSsid':(0,15),'AprsSymbol':(0,10),'AprsPower':(0,2),'FLock':(0,9)}
TOGGLE=set('Tdr BusyLock TxForbid Beep ActionBeep Wn Tail AniTx AprsDevInfo AprsBatVolt Vox'.split())
SPECIAL_EDIT='Offse BattCal AprsCall AprsDevName AprsComment AprsFreq AprsLat AprsLon'.split()
NONSCALAR=set(SPECIAL_EDIT+['Info','ChipId','Reset'])
DYNAMIC={'Step':3,'AniCall':4,'TxPr':5,'RxCts':6,'TxCts':6,'BootSnd':7,'BkIn':8,'Theme':9,**{x:10 for x in 'Side1Short Side1Long Side2Short Side2Long BandShort BandLong'.split()}}

def old_adjust(id,cur,up):
    if id>=58:return 0,cur
    n=OLD_IDS[id]
    if n in CLAMP:
        lo,hi=CLAMP[n];return 1,min(cur+1,hi) if up else max(cur-1,lo)
    if n in TOGGLE:return 2,C.c_int32(1-cur).value
    return DYNAMIC.get(n,0),cur

def old_action(id,editing,key,event):
    if id>58 or event not in (1,2):return 0
    if id==58:
        if key in (1,2):return key
        return {3:3,4:4}.get(key,0) if event==1 else 0
    name=OLD_IDS[id]
    if editing and name in SPECIAL_EDIT:return 0 # adapter invokes specialized editor
    if key in (1,2):
        if not editing:return key
        if name=='Info':return 12
        if name=='Reset':return 0
        return 9 if key==1 else 10
    if event!=1:return 0
    if key==5 and editing and name not in NONSCALAR:return 11
    if key==3:return 5 if not editing else 13 if name=='Reset' else 6
    if key==4:return 7 if editing else 8
    return 0

@pytest.fixture(scope='module',params=['native','cortex-m0','cortex-m4'])
def engine(request,tmp_path_factory):
    mode=request.param;d=tmp_path_factory.mktemp('settings-'+mode);src=COMMON/'flux_settings.c'
    if mode=='native':
        so=d/'policy.so';subprocess.run(['cc','-std=c11','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',str(src),'-o',str(so)],check=True);lib=C.CDLL(str(so));U=C.c_uint32;I=C.c_int32
        lib.flux_setting_adjust.argtypes=[U,I,U,C.POINTER(I)];lib.flux_setting_adjust.restype=U
        for name,args,res in [('flux_menu_action',[U,U,U,U],U),('flux_setting_floor',[U],I),('flux_setting_editor',[U],U)]:f=getattr(lib,name);f.argtypes=args;f.restype=res
        def adjust(i,v,up):n=I();r=lib.flux_setting_adjust(i,v,up,C.byref(n));return r,n.value
        return adjust,lib.flux_menu_action,lib.flux_setting_floor,lib.flux_setting_editor
    import unicorn as u
    from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
    obj=d/'policy.o';elf=d/'policy.elf';b=d/'policy.bin'
    subprocess.run(['clang','--target=thumbv6m-none-eabi' if mode=='cortex-m0' else '--target=thumbv7em-none-eabi',f'-mcpu={mode}','-mthumb','-Oz','-ffreestanding','-Wall','-Wextra','-Werror','-c',str(src),'-o',str(obj)],check=True)
    subprocess.run(['ld.lld',f'-Ttext={BASE:#x}','-e','flux_menu_action','-o',str(elf),str(obj)],check=True);subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(b)],check=True)
    syms={l.split()[-1]:int(l.split()[0],16) for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if len(l.split())==3 and l.split()[1] in ('T','t')}
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS);m.mem_map(0x08000000,0x20000);m.mem_write(BASE,b.read_bytes());m.mem_map(0x20000000,0x8000)
    def call(name,*args):
        for r,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):m.reg_write(r,v&0xffffffff)
        m.reg_write(UC_ARM_REG_SP,0x20007ff0);m.reg_write(UC_ARM_REG_LR,STOP|1);m.emu_start(syms[name]|1,STOP,count=1000);assert m.reg_read(UC_ARM_REG_PC)==STOP
        return C.c_int32(m.reg_read(UC_ARM_REG_R0)).value
    def adjust(i,v,up):r=call('flux_setting_adjust',i,v,up,DATA);return r,struct.unpack('<i',m.mem_read(DATA,4))[0]
    return adjust,lambda *a:call('flux_menu_action',*a),lambda i:call('flux_setting_floor',i),lambda i:call('flux_setting_editor',i)

def test_all_scalar_domains(engine):
    adjust,_,floor,editor=engine
    for id in [*range(59),255,0xffffffff]:
        for v in (-2147483648,-128,-127,-1,0,1,2,3,4,9,10,12,15,127,128,255,259,2147483647):
            for up in (0,1):assert adjust(id,v,up)==old_adjust(id,v,up),(id,v,up)
        name=OLD_IDS[id] if id<58 else None
        assert floor(id)==(-1 if name in ('AniCall','RxCts','TxCts') else 1 if name=='VoxLv' else 0)
        if id<58:assert (editor(id)==0)==(name not in NONSCALAR)
        else:assert editor(id)==255

def test_all_menu_transitions(engine):
    _,action,_,_=engine
    for id in [*range(59),255,0xffffffff]:
        for editing in (0,1):
            for key in range(7):
                for event in range(4):assert action(id,editing,key,event)==old_action(id,editing,key,event),(id,editing,key,event)

def test_descriptor_and_c_metadata(tmp_path):
    assert OLD_IDS==NAMES and (COMMON/'flux_settings_schema.h').read_text()==c_header()
    # Explicit expected group order for both Designer and non-Designer profiles.
    groups=['Sql Step Tot Tdr Save BusyLock TxForbid Wn TxPr RxCts TxCts Sftd Offse Scrm ScanMd Rit ChDisp BkIn','Beep ActionBeep Vox VoxLv VoxDly Rtone Tail Rptrl Roge','Abr AutoLk Contrast Theme','Side1Short Side1Long Side2Short Side2Long BandShort BandLong','AniTx AniCall','AprsCall AprsFreq AprsLat AprsLon AprsPath AprsDevInfo AprsDevName AprsBatVolt AprsComment AprsSsid AprsSymbol AprsPower','FLock BattCal BootMode BootSnd Info ChipId Reset']
    assert [g['items'] for g in D['groups']]==[g.split() for g in groups]
    src=tmp_path/'meta.c';src.write_text('''#include "flux_settings_menu.h"
const char *label(unsigned i){return flux_setting_label(i);}
const char *group(unsigned i){return flux_settings_group_label(i);}
unsigned item(unsigned g,unsigned i,unsigned caps){return flux_settings_group_item(g,i,caps);}
''');so=tmp_path/'meta.so';subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror','-I'+str(COMMON),str(src),'-o',str(so)],check=True);lib=C.CDLL(str(so));lib.label.restype=C.c_char_p;lib.group.restype=C.c_char_p
    for i,x in enumerate(ITEMS):assert lib.label(i).decode()==x['label']
    assert lib.label(58) is None and lib.group(7) is None
    for g,grp in enumerate(groups):
        assert lib.group(g).decode()==D['groups'][g]['label']
        for cap in (0,1):
            expected=[OLD_IDS.index(n) for n in grp.split() if cap or n!='Theme']
            assert [lib.item(g,i,cap) for i in range(len(expected)+1)]==expected+[58]
    assert lib.item(7,0,1)==58

def test_linked_field_table_exact_typed_access(tmp_path):
    """Opt-in: test exact generated backend field map from a linked research build."""
    generated=os.environ.get('K6_SETTINGS_GENERATED')
    if not generated:pytest.skip('set K6_SETTINGS_GENERATED to linked field-table Aura source')
    p=Path(generated);ops=(p/'src/app/settings_ops.rs').read_text();f=(p/'src/flash_map.rs').read_text();s=f[f.index('pub struct Settings {'):f.index('/// Size of the serialised Settings')].strip();decl=ops[ops.index('// K6 backend only;'):];rows=re.findall(r'field_offset\(core::mem::offset_of!\(BackendSettings,(\w+)\),(\d+)\), // (\w+)',decl)
    assert len(rows)==38 and len({x[0] for x in rows})==38
    protected={'Tot','BusyLock','TxForbid','VoxLv','VoxDly','AniTx','BkIn','AprsPower','FLock','Sql','Tdr','Vox','Save','Abr','ChDisp','Scrm','Roge','Beep','Tail','Rptrl','AutoLk','BootMode'}
    cases=[]
    for field,flags,name in rows:
        flags=int(flags);assert not (flags&512 and name in protected)
        idx=OLD_IDS.index(name);expr='v!=0' if flags&256 else 'v as u8'
        cases.append(f'''{{let mut state:BackendSettings=unsafe{{core::mem::zeroed()}}; let d=FIELD_MAP[{idx}];assert_eq!(d&768,{flags});for v in [-1,0,1,127,255,256] {{state.{field}={expr};assert_eq!(direct_get(&state,d),state.{field} as i32);'''+(f'''let mut expected=state;expected.{field}={expr};direct_put(&mut state,d,v);assert_eq!(state,expected);''' if flags&512 else '')+'}}')
    source=tmp_path/'field.rs';source.write_text('mod flash_map {#[derive(Clone,Copy,PartialEq,Debug)]\n'+s+'\n}\n'+decl+'\nfn main(){\n'+'\n'.join(cases)+'\n}\n');exe=tmp_path/'field';subprocess.run(['rustc','--edition=2021','-O',str(source),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)
