#!/usr/bin/env python3
"""One active portable editor replaces eight K6 transient buffers (research)."""
from pathlib import Path
import re
HERE=Path(__file__).resolve().parent;ROOT=HERE/'build/aura-fd6818b-port/src';APP=ROOT/'app'
def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b,1)
def transform():
    files={}
    p=APP/'settings.rs';s=p.read_text();a=s.index('    pub(super) offset_input:');b=s.index('\n}',a);s=s[:a]+'    pub(super) editor:super::settings_editor::Edit,'+s[b:];a=s.index('            offset_input: DigitInput::new(),');b=s.index('        }',a);s=s[:a]+'            editor:super::settings_editor::Edit::new(),\n'+s[b:];files[p]=s
    p=APP/'keys.rs';s=p.read_text();a=s.index('    if app.settings_ui.editing && item == settings::SettingItem::Offse');b=s.index('    match shared_settings_action',a)
    s=s[:a]+'''    if app.settings_ui.editing && app.settings_ui.editor.kind!=0 {
        dispatch_shared_editor(app,syst,item,ev);
        return;
    }
\n'''+s[b:]
    a=s.index('        5 => {',s.index('fn dispatch_settings('));b=s.index('        6 =>',a)
    s=s[:a]+'''        5 => {
            use settings::SettingItem::*;
            let initial:&[u8]=match item{AprsCall=>&app.settings.aprs_callsign,AprsDevName=>&app.settings.aprs_dev_name,AprsComment=>&app.settings.aprs_custom_comment,_=>&[]};
            let neg=match item{AprsLat=>app.settings.aprs_lat<0,AprsLon=>app.settings.aprs_lon<0,_=>false};
            app.settings_ui.editor.begin(item as u32,initial,neg);
            if app.settings_ui.editor.kind==0{app.settings_ui.snapshot=settings_ops::current_value(app,item);}
            app.settings_ui.editing=true;
        }
'''+s[b:]
    a=s.index('fn dispatch_offset_input(');b=s.index('\n}',s.index('fn commit_aprs_coord_input(',a))+2
    s=s[:a]+'''// Keep all typed effects and persistence in the radio backend.
#[inline(never)]
fn dispatch_shared_editor(app:&mut App,syst:&mut SYST,item:settings::SettingItem,ev:KeyEvent){
    use settings::SettingItem::*;
    let action=app.settings_ui.editor.event(ev);
    if action==0{return;}
    if action==1{
        let mut save=false;
        let n=app.settings_ui.editor.value();
        match item{
            AprsCall=>{app.settings_ui.editor.text(&mut app.settings.aprs_callsign);save=true;}
            AprsDevName=>{app.settings_ui.editor.text(&mut app.settings.aprs_dev_name);save=true;}
            AprsComment=>{app.settings_ui.editor.text(&mut app.settings.aprs_custom_comment);save=true;}
            BattCal=>{
                let raw12=app.battery_raw12_avg() as u32;
                if let Some(v)=(raw12*BATTERY_CAL_REFERENCE_CV as u32).checked_div(n){
                    settings_ops::apply(app,syst,BattCal,v.clamp(1,u16::MAX as u32) as i32);save=true;
                }
            }
            _ if app.settings_ui.editor.len!=0=>{
                match item{
                    Offse=>{settings_ops::apply(app,syst,item,(n*100) as i32);save=true;}
                    AprsFreq=>{settings_ops::apply(app,syst,item,(n*1000).clamp(100_000_000,999_999_999) as i32);save=true;}
                    AprsLat|AprsLon=>{
                        let lat=item==AprsLat;let v=super::ddmm_to_microdeg(n,lat);
                        let v=if app.settings_ui.editor.negative!=0{-v}else{v};
                        if lat{app.settings.aprs_lat=v.clamp(-90_00000,90_00000);}else{app.settings.aprs_lon=v.clamp(-180_00000,180_00000);}save=true;
                    }
                    _=>{}
                }
            }
            _=>{}
        }
        if save{app.save_settings();}
    }
    app.settings_ui.editor.kind=0;app.settings_ui.editing=false;
}
'''+s[b:];files[p]=s
    p=APP/'settings_ops.rs';s=p.read_text()
    # Keep original stored-value display, replace only editing branch.
    for n,dot in [('battery_input',1),('offset_input',3),('aprs_freq_input',3)]:
        s=once(s,f'app.settings_ui.{n}.write_display({dot}, w);','app.settings_ui.editor.display(w);')
    for n in ('aprs_call_edit','aprs_dev_name_edit','aprs_comment_edit'):
        s=once(s,f'write_name_plain(&app.settings_ui.{n}.buf, w);','app.settings_ui.editor.display(w);')
    a=s.index('                match item {',s.index('SettingItem::AprsLat | SettingItem::AprsLon => {',s.index('pub fn value_text_for(')));b=s.index('            } else {',a);s=s[:a]+'                app.settings_ui.editor.display(w);\n'+s[b:];files[p]=s
    p=APP/'mod.rs';s=p.read_text();s=once(s,'mod settings;','mod settings;\nmod settings_editor;')
    for n in ('aprs_call_edit','aprs_dev_name_edit','aprs_comment_edit'):
        s=once(s,f'Some(self.settings_ui.{n}.cursor)','Some(self.settings_ui.editor.cursor as usize)')
    a=s.index('    pub fn poll_aprs_call_timeout(');b=s.index('    // contacts app UI',a)
    s=s[:a]+'''    pub fn poll_settings_editor_timeout(&mut self){
        if self.mode==Mode::Settings && self.settings_ui.editing && self.settings_ui.group.is_some(){
            self.settings_ui.editor.tick();
        }
    }

'''+s[b:];files[p]=s
    p=ROOT/'main.rs';s=p.read_text()
    s=once(s,'        app.poll_aprs_call_timeout();\n        app.poll_aprs_dev_name_timeout();\n        app.poll_aprs_comment_timeout();','        app.poll_settings_editor_timeout();');files[p]=s
    # Refuse incomplete migration.
    for p,s in files.items():assert not re.search(r'settings_ui\.(?:offset_input|battery_input|aprs_\w+(?:_input|_edit|_neg))',s),p
    for p,s in files.items():p.write_text(s)
    (APP/'settings_editor.rs').write_text((HERE/'settings-editor.rs').read_text())
if __name__=='__main__':transform()
