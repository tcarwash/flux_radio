#!/usr/bin/env python3
"""Consolidate settings row presentation into a build-bound portable formatter."""
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE/'build/aura-fd6818b-port/src'
def transform():
    p=ROOT/'app/settings_ops.rs';s=p.read_text()
    a=s.index('pub fn value_text_for(');b=s.index('// K6 backend only;',a)
    old=s[a:b]
    # Do not silently drop dynamic labels / existing edit presentation.
    for name in ('Info','Theme','ChipId','Reset','RxCts','TxCts','AprsCall','AprsDevName','AprsComment','FLock','AprsSymbol','Side1Short','Side1Long','Side2Short','Side2Long','BandShort','BandLong'):
        assert 'SettingItem::'+name in old
    info=old[old.index('        SettingItem::Info =>'):old.index('        SettingItem::ChipId =>')]
    key_labels=old[old.index('        SettingItem::Side1Short\n'):old.index('        #[cfg(not(k6_settings_page))]\n        SettingItem::BkIn')]
    symbol=old[old.index('        SettingItem::AprsSymbol =>'):old.index('        #[cfg(not(k6_settings_page))]\n        SettingItem::AprsPower')]
    s=s[:a]+'''pub fn value_text_for(app:&mut App,index:usize,item:SettingItem,w:&mut dyn Write){
    if app.settings_ui.is_editing(index) && app.settings_ui.editor.kind!=0 {
        app.settings_ui.editor.display(w);return;
    }
    match item {
'''+info+key_labels+symbol+'''        SettingItem::AprsCall|SettingItem::AprsDevName|SettingItem::AprsComment=>{
            let data:&[u8]=match item{
                SettingItem::AprsCall=>&app.settings.aprs_callsign,
                SettingItem::AprsDevName=>&app.settings.aprs_dev_name,
                _=>&app.settings.aprs_custom_comment[..10],
            };
            for &b in data{if b==0{break;}let _=w.write_char(if b==255{' '}else{b as char});}
        }
        _=>flux_settings_view_v2(app,item,app.settings_ui.is_editing(index),w),
    }
}
// Stable build marker selects the matching page ABI in the offline packer.
// No exported module API or persistent layout changes.
#[no_mangle]
#[inline(never)]
fn flux_settings_view_v2(app:&mut App,item:SettingItem,editing:bool,w:&mut dyn Write){
    let mut v=current_value(app,item);
    let aux=match item{
        SettingItem::Step=>STEP_LIST_DECI_HZ[v.clamp(0,STEP_LIST_DECI_HZ.len() as i32-1) as usize] as u32,
        SettingItem::Rtone=>RTONE_HZ_DIV_10[v.clamp(0,3) as usize] as u32*10,
        SettingItem::TxPr=>u32::from(cfg!(k6_el_power)),
        SettingItem::BattCal=>app.battery_voltage_cv() as u32,
        SettingItem::ChipId=>{v=app.chip_id() as i32;0}
        SettingItem::Reset=>u32::from(editing),
        SettingItem::RxCts|SettingItem::TxCts=>{
            let side=&app.sides[app.master];
            match if item==SettingItem::RxCts{side.cfg.subaudio_rx}else{side.cfg.subaudio_tx}{
                SubAudio::None=>0,
                SubAudio::Ctcss(hz)=>{v=hz as i32;1}
                SubAudio::Dcs{code,inverted}=>{v=code as i32;if inverted{3}else{2}}
            }
        }
        _=>0,
    };
    let Some(dst)=super::chanmgr::load_system_page(app,20,1) else{let _=w.write_str("PAGE MISSING");return;};
    let mut out=[0u8;32];
    unsafe{
        let f:unsafe extern "C" fn(u32,i32,u32,*mut u8)->i32=core::mem::transmute(core::ptr::read_unaligned(dst.add(24).cast::<u32>()));
        let n=f(item as u32,v,aux,out.as_mut_ptr());
        if (0..=32).contains(&n){if let Ok(t)=crate::out::display_text(&out[..n as usize]){let _=w.write_str(t);}}
    }
}

'''+s[b:]
    q=ROOT/'app/mod.rs';t=q.read_text();a=t.index('    pub fn settings_show_arrows(');b=t.index('    pub fn settings_about_page',a)
    t=t[:a]+'''    pub fn settings_show_arrows(&self)->bool{
        self.settings_ui.group.is_some() && self.settings_ui.editing && self.settings_ui.editor.kind==0
    }

'''+t[b:]
    a=t.index('        match self.current_setting_item() {',t.index('    pub fn settings_cursor('));b=t.index('\n    }',a)
    t=t[:a]+'''        if (3..=5).contains(&self.settings_ui.editor.kind){Some(self.settings_ui.editor.cursor as usize)}else{None}'''+t[b:]
    p.write_text(s);q.write_text(t)
if __name__=='__main__':transform()
