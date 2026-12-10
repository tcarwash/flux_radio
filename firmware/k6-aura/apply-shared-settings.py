#!/usr/bin/env python3
"""Wire generated K6 settings to portable metadata and pure menu policy.

Research profile only. Do not change stored settings layout or hardware actions.
"""
import re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'tools'))
from flux_settings_schema import load,POLICIES,EDITORS
D=load();items=D['items'];groups=D['groups'];ROOT=HERE/'build/aura-fd6818b-port/src/app'

def replace_once(s,a,b):
    if s.count(a)!=1:raise ValueError('settings source drift: '+a[:100])
    return s.replace(a,b,1)

def cfg(x):return '#[cfg(k6_designer)] ' if x=='Theme' else ''

def rewrite_metadata(s):
    # Verify legacy source agrees before replacing any user-visible metadata.
    assert dict(re.findall(r'SettingItem::(\w+) => "([^"]+)"',s))=={x['name']:x['label'] for x in items}
    gs=s[s.index('impl SettingsGroup'):s.index('#[allow(dead_code)]')];a=gs[gs.index('pub fn items'):]
    actual={m[1]:re.findall(r'SettingItem::(\w+)',m[2]) for m in re.finditer(r'SettingsGroup::(\w+) => (.*?)(?=\n\s*SettingsGroup::|\n        \}\n    \})',a,re.S)}
    assert actual=={g['name']:g['items'] for g in groups}
    assert dict(re.findall(r'SettingsGroup::(\w+) => "([^"]+)"',gs))=={g['name']:g['label'] for g in groups}
    start=s.index('pub enum SettingItem {');end=s.index('\n}',start)+2
    old=s[start:end];assert re.findall(r'^    (\w+),$',old,re.M)==[x['name'] for x in items]
    s=s[:start]+'#[repr(u8)]\npub enum SettingItem {\n'+''.join(f'    {cfg(x["name"])}{x["name"]} = {x["id"]},\n' for x in items)+'}'+s[end:]
    start=s.index('impl SettingsGroup');end=s.index('#[allow(dead_code)]',start)
    s=s[:start]+'''impl SettingsGroup {
    pub fn label(self)->&'static str {match self {
'''+''.join(f'        Self::{g["name"]} => "{g["label"]}",\n' for g in groups)+'''    }}
    pub fn items(self)->&'static [SettingItem] {match self {
'''+''.join(f'        Self::{g["name"]} => &['+', '.join(cfg(n)+'SettingItem::'+n for n in g['items'])+'],\n' for g in groups)+'''    }}
}

'''+s[end:]
    start=s.index('impl SettingItem {');end=s.index('/// Standard CTCSS',start)
    s=s[:start]+'''impl SettingItem {
    pub fn label(self)->&'static str {match self {
'''+''.join(f'        {cfg(x["name"])}Self::{x["name"]} => "{x["label"]}",\n' for x in items)+'''    }}
    pub fn is_placeholder(self)->bool{false}
    pub fn is_scalar(self)->bool{unsafe{flux_setting_editor(self as u32)}==0}
}
unsafe extern "C" {fn flux_setting_editor(id:u32)->u32;}

'''+s[end:]
    return s.replace('unsafe{flux_setting_editor(self as u32)}==0','(unsafe{flux_setting_editor(self as u32)})==0')

def rewrite_adjust(s):
    start=s.index('    let new_val = match item {',s.index('pub(super) fn adjust('));end=s.index('    apply(app, syst, item, new_val);',start)
    old=s[start:end]
    # Retain dynamic policy branches verbatim; verify fixed cases against descriptor.
    fixed={m[1]:(int(m[2]),int(m[3])) for m in re.finditer(r'SettingItem::(\w+) => clamp_step\(cur, up, (-?\d+), (-?\d+)\),',old)}
    assert fixed=={x['name']:(x['lo'],x['hi']) for x in items if x['policy']=='clamp'}
    toggles=set(re.findall(r'SettingItem::(\w+)',old[old.index('        SettingItem::Tdr'):old.index(' => 1 - cur,')]))|{'Vox'}
    assert toggles=={x['name'] for x in items if x['policy']=='toggle'}
    # Only replace the scalar cases. Existing dynamic paths still own capability
    # checks, key assignment catalog lookup, CW condition and theme selection.
    old=re.sub(r'^        SettingItem::\w+ => clamp_step\(cur, up, -?\d+, -?\d+\),\n','',old,flags=re.M)
    old=re.sub(r'^        SettingItem::Tdr\n.*?=> 1 - cur,\n','',old,flags=re.M|re.S,count=1)
    old=replace_once(old,'        SettingItem::Vox => 1 - cur,\n','')
    old=replace_once(old,'    let new_val = match item {','''    unsafe extern "C" {fn flux_setting_adjust(id:u32,cur:i32,up:u32,next:*mut i32)->u32;}
    let mut candidate=cur;
    let policy=unsafe{flux_setting_adjust(item as u32,cur,up as u32,&mut candidate)};
    let new_val = if policy<=2 {candidate} else {match item {''')
    old=replace_once(old,'    };\n','    }};\n')
    s=s[:start]+old+s[end:]
    start=s.index('pub(super) fn scalar_floor(');end=s.index('pub(super) fn apply(',start)
    s=s[:start]+'''pub(super) fn scalar_floor(item:SettingItem)->i32{
    unsafe extern "C" {fn flux_setting_floor(id:u32)->i32;}
    unsafe{flux_setting_floor(item as u32)}
}

'''+s[end:]
    # Stable repr(u8) now uses the identical existing page IDs. No remapping table.
    if 'let field=match item {' in s:
        a=s.index('let field=match item {');b=s.index('    let v=current_value(app,item);',a)
        assert re.findall(r'SettingItem::(\w+) => (\d+),',s[a:b])==[(x['name'],str(x['id'])) for x in items]
        s=s[:a]+'let field=item as u32;\n'+s[b:]
    return s

def rewrite_fields(s,flash_map):
    # Target-private compact field table. Only exact primitive accessors are
    # accepted. The generated compiler-derived offsets are never persisted or
    # exposed through the portable ABI. Keep side-effecting setters explicit.
    start=s.index('pub(super) fn current_value(');end=s.index('pub(super) fn adjust(',start)
    get=s[start:end];a=s.index('pub(super) fn apply(');b=s.index('// UI getters',a);put=s[a:b]
    fields=dict(re.findall(r'pub (\w+): (u8|bool),',flash_map[flash_map.index('pub struct Settings {'):flash_map.index('/// Size of the serialised Settings')]))
    rows={};checks=[]
    # Keep TX control and calibration writes in the explicit backend match.
    protected={'Tot','BusyLock','TxForbid','VoxLv','VoxDly','AniTx','BkIn','AprsPower'}
    for m in list(re.finditer(r'^        SettingItem::(\w+) => app.settings.(\w+) as i32,\n',get,re.M)):
        name,field=m.groups()
        if field not in fields:continue
        typ=fields[field];expr='v as u8' if typ=='u8' else 'v != 0'
        setter=f'        SettingItem::{name} => app.settings.{field} = {expr},\n'
        write=setter in put and name not in protected
        if write:put=replace_once(put,setter,'')
        get=replace_once(get,m[0],'');rows[name]=(field,typ,write)
    assert len(rows)>=25
    for name,(field,typ,write) in rows.items():
        checks.append(f'    let _: &{typ} = &s.{field};')
    decl='\n// K6 backend only; compile-time type and offset checks on each actual field.\nuse crate::flash_map::Settings as BackendSettings;\nconst fn field_offset(offset:usize,flags:u16)->u16{assert!(offset<256);offset as u16|flags}\n#[allow(dead_code)]\nfn verify_field_types(s:&BackendSettings){\n'+ '\n'.join(checks)+'\n}\n'
    decl+='const FIELD_MAP:[u16;58]=[\n'
    for x in items:
        name=x['name']
        if name not in rows:decl+='    0xffff,\n';continue
        field,typ,write=rows[name];flags=(256 if typ=='bool' else 0)|(512 if write else 0)
        decl+=f'    field_offset(core::mem::offset_of!(BackendSettings,{field}),{flags}), // {name}\n'
    decl+='''];
#[inline(never)]
fn direct_get(s:&BackendSettings,desc:u16)->i32{
    // SAFETY: descriptor comes exclusively from FIELD_MAP, whose offsets and
    // primitive field types are checked by the compiler. bool is read as bool.
    unsafe{let p=(s as *const BackendSettings).cast::<u8>().add((desc&255) as usize);
        if desc&256!=0 {i32::from(*p.cast::<bool>())}else{i32::from(*p)}}
}
#[inline(never)]
fn direct_put(s:&mut BackendSettings,desc:u16,v:i32){
    // Only compiler-checked primitive fields with exact original plain setter.
    unsafe{let p=(s as *mut BackendSettings).cast::<u8>().add((desc&255) as usize);
        if desc&256!=0 {*p.cast::<bool>()=v!=0;}else{*p=v as u8;}}
}
'''
    get=replace_once(get,'    let side = &app.sides[app.master];','    let desc=FIELD_MAP[item as usize];\n    if desc!=0xffff{return direct_get(&app.settings,desc); }\n    let side = &app.sides[app.master];')
    put=replace_once(put,'    match item {','    let desc=FIELD_MAP[item as usize];\n    if desc!=0xffff && desc&512!=0 {direct_put(&mut app.settings,desc,v);return;}\n    match item {')
    return s[:start]+get+s[end:a]+put+s[b:]+decl

def rewrite_keys(s):
    start=s.index('fn dispatch_settings(app:');end=s.index('fn dispatch_offset_input(',start);p=s[start:end]
    # Keep the eight specialized editor dispatches and begin-edit initialization.
    a=p.index('    match ev.kind {');b=p.index('                if !app.settings_ui.editing {',p.index('KeyId::Menu if',a));c=p.index('                } else if item == settings::SettingItem::Reset {',b)
    begin=p[b+len('                if !app.settings_ui.editing {\n'):c]
    # Begin code is unchanged; no hardware effects are added by the reducer.
    p=p[:a]+'''    match shared_settings_action(item as u32,app.settings_ui.editing,ev) {
        1 | 2 => {let len=app.settings_item_count();let prev=ev.key==KeyId::Up;
            app.settings_ui.index=if prev {(app.settings_ui.index+len-1)%len}else{(app.settings_ui.index+1)%len};}
        5 => {
'''+begin+'''        }
        6 => {app.settings_ui.editing=false;
            if item!=settings::SettingItem::Info && item!=settings::SettingItem::ChipId {app.save_settings();}}
        7 => {if item!=settings::SettingItem::Info && item!=settings::SettingItem::ChipId && item!=settings::SettingItem::Reset {
            settings_ops::apply(app,syst,item,app.settings_ui.snapshot);}
            app.settings_ui.editing=false;}
        8 => {let current=app.settings_ui.group;app.settings_ui.group=None;
            app.settings_ui.index=current.and_then(|g|settings::SETTINGS_GROUPS.iter().position(|grp|grp==&g)).unwrap_or(0);}
        9 | 10 => settings_ops::adjust(app,syst,item,ev.key==KeyId::Up),
        11 => settings_ops::apply(app,syst,item,settings_ops::scalar_floor(item)),
        12 => app.settings_ui.info_page=(app.settings_ui.info_page+1)%3,
        13 => settings_ops::factory_reset(app),
        _=>{}
    }
}

#[inline(never)]
fn shared_settings_action(id:u32,editing:bool,ev:KeyEvent)->u32{
    unsafe extern "C" {fn flux_menu_action(id:u32,editing:u32,key:u32,event:u32)->u32;}
    let key=match ev.key {KeyId::Up=>1,KeyId::Down=>2,KeyId::Menu=>3,KeyId::Exit=>4,KeyId::Digit0=>5,_=>0};
    let event=match ev.kind {KeyEventKind::Single=>1,KeyEventKind::Repeat=>2,_=>0};
    unsafe{flux_menu_action(id,editing as u32,key,event)}
}
fn dispatch_settings_group(app:&mut App,_syst:&mut SYST,ev:KeyEvent){
    match shared_settings_action(58,false,ev) {
        1|2=>{let len=settings::SETTINGS_GROUPS.len();let up=ev.key==KeyId::Up;
            app.settings_ui.index=if up {(app.settings_ui.index+len-1)%len}else{(app.settings_ui.index+1)%len};}
        3=>{let group=settings::SETTINGS_GROUPS[app.settings_ui.index];app.settings_ui.group=Some(group);app.settings_ui.index=0;}
        4=>settings_ops::exit(app),
        _=>{}
    }
}

'''
    return s[:start]+p+s[end:]

if __name__=='__main__':
    # Compute all rewrites before modifying any file, fail closed on drift.
    files={'settings.rs':rewrite_metadata,'settings_ops.rs':rewrite_adjust,'keys.rs':rewrite_keys}
    out={ROOT/n:f((ROOT/n).read_text()) for n,f in files.items()}
    import os
    if os.environ.get('K6_SETTINGS_FIELD_TABLE')=='1':
        p=ROOT/'settings_ops.rs';out[p]=rewrite_fields(out[p],(ROOT.parent/'flash_map.rs').read_text())
    for p,s in out.items():p.write_text(s)
