"""Expose packed KUL2 IDs; cache only visible names, never 255 name records."""
from pathlib import Path
import sys
root=Path(sys.argv[1])/'src'
def replace(s,a,b):
    if s.count(a)!=1:raise SystemExit(f'extended IDs: expected one anchor {a[:120]!r}')
    return s.replace(a,b,1)
p=root/'app/pager.rs';s=p.read_text()
s=replace(s,'        rl!("K6 LIB SPI read timeout addr={:#x} len={}", addr, n);\n','')
s=replace(s,'const KL_SLOTS: i32 = 32;','const KL_SLOTS: i32 = 255;\nconst CATALOG_MAX:usize=126;')
s=s.replace('!(slot<=8 || (16..32).contains(&slot))','slot==255').replace('!(slot <= 8 || (16..32).contains(&slot))','slot==255')
s=replace(s,'slots: [u8; KL_SLOTS as usize],','slots: [u8; CATALOG_MAX],')
s=replace(s,'names: [[u8; 12]; KL_SLOTS as usize],','actions: [u8; CATALOG_MAX],\n    name_ids: [u8;6],\n    names: [[u8;12];6],')
s=replace(s,'slots: [0; KL_SLOTS as usize], names: [[0; 12]; KL_SLOTS as usize]','slots: [0; CATALOG_MAX], actions:[0;CATALOG_MAX], name_ids:[255;6], names:[[0;12];6]')
s=replace(s,'static mut ACTION_IDS: [u8;32] = [0;32];','static mut ACTION_LABEL:[u8;12]=[0;12];')
a=s.index('    // Read-only discovery; no module is armed or executed here.',s.index('fn key_catalog_refresh'))
b=s.index('\n}',a)
s=s[:a]+s[b:]
a=s.index('    for n in 0..32 {',s.index('fn action_slot'))
b=s.index('    slot\n}',a)
s=s[:a]+'''    let m=menu();
    for n in 0..m.n as usize {
        if m.actions[n]==id {
            if slot.is_some(){return None;}
            slot=Some(m.slots[n]);
        }
    }
'''+s[b:]
a=s.index('    let m=menu();',s.index('fn key_module_label'))
b=s.index('\n}',a)
s=s[:a]+'''    let mut info=ffi::KlInfo::default();
    if unsafe{ffi::kl_info(slot as i32,&LIB_FL,&mut info)}!=0{return None;}
    unsafe{
        ACTION_LABEL=info.name;
        let name=&*core::ptr::addr_of!(ACTION_LABEL);
        let len=name.iter().position(|&c|c==0).unwrap_or(12);
        core::str::from_utf8(&name[..len]).ok().filter(|s|!s.is_empty())
    }'''+s[b:]
a='    let name = &m.names[(i - MENU_CORE) as usize];'
s=replace(s,a,'''    let index=(i as usize)%6;
    if m.name_ids[index]!=slot {
        let mut info=ffi::KlInfo::default();
        m.names[index]=if unsafe{ffi::kl_info(slot as i32,&LIB_FL,&mut info)}==0{info.name}else{[0;12]};
        m.name_ids[index]=slot;
    }
    let name=&m.names[index];''')
s=replace(s,"    if slot >= 10 {\n        out[5] = b'0' + slot / 10;",'''    if slot>=100 {
        out[5]=b'0'+slot/100;
        out[6]=b'0'+(slot/10)%10;
        out[7]=b'0'+slot%10;
        8
    } else if slot >= 10 {
        out[5] = b'0' + slot / 10;''')
a=s.index('    m.n = 0;',s.index('fn refresh_catalog'))
b=s.index('\n}',a)
s=s[:a]+'''    unsafe extern "C" {fn kl_catalog(fl:*const ffi::KlFlash,ids:*mut u8,actions:*mut u8)->i32;}
    let n=unsafe{kl_catalog(&LIB_FL,m.slots.as_mut_ptr(),m.actions.as_mut_ptr())};
    m.n=n.clamp(0,CATALOG_MAX as i32) as u8;
    m.name_ids=[255;6];'''+s[b:]
p.write_text(s)

# Selection 0 = factory, 1..255 maps to ID 0..254. Existing low action
# beep bits remain; two spare bk_in bits hold selection high bits.
p=root/'flash_map.rs';s=p.read_text()
s=replace(s,'theme_selection: if buf[161] == 255 {0} else {(buf[161] >> 2).min(33)},','theme_selection: if buf[162]&0x20!=0 {(buf[161]>>2)|(buf[162]&0xc0)} else {0},')
s=replace(s,'bk_in: buf[162].min(2),','bk_in: (buf[162]&3).min(2),')
s=replace(s,'(self.theme_selection.min(33)<<2)','(self.theme_selection<<2)')
s=replace(s,'buf[162] = self.bk_in;','buf[162] = self.bk_in | 0x20 | (self.theme_selection&0xc0);')
p.write_text(s)
p=root/'ui/designer.rs';s=p.read_text()
s=replace(s,'match selection{0=>BENCH_SLOT,2..=33=>u32::from(selection-2),_=>255}','if selection==0{BENCH_SLOT}else{u32::from(selection-1)}')
s=s.replace('if v<=1 {','if v==0 {').replace('u32::from(v-2)','u32::from(v-1)').replace('slot >= 32','slot >= 255')
p.write_text(s)
p=root/'app/settings_ops.rs';s=p.read_text()
a=s.index('            let mut next=cur;',s.index('SettingItem::Theme => {'))
b=s.index('\n        },',a)
s=s[:a]+"""            let mut next=cur.clamp(0,255) as u8;
            loop {
                next=super::pager::next_theme(app,next,up);
                if next==0 || crate::ui::designer::open_theme(app,(next-1) as u32).is_some(){break;}
            }
            i32::from(next)"""+s[b:]
s=s.replace('v.clamp(0,33) as u8','v.clamp(0,255) as u8')
p.write_text(s)
p=root/'app/pager.rs';s=p.read_text()
s=s.replace('app.settings.theme_selection==slot+2 || app.settings.theme_selection==0','app.settings.theme_selection==slot+1')
s=s.replace('app.settings.theme_selection=1;','app.settings.theme_selection=0;')
s += """
#[cfg(k6_designer)]
pub(super) fn next_theme(app:&mut App,selection:u8,up:bool)->u8{
    unsafe extern "C" {fn kl_next_theme(fl:*const ffi::KlFlash,current:u32,up:i32)->i32;}
    unsafe {
        CB_NOR=&mut app.storage.norflash;
        (kl_next_theme(&LIB_FL,selection.wrapping_sub(1) as u32,up as i32) as u8).wrapping_add(1)
    }
}
"""
p.write_text(s)
