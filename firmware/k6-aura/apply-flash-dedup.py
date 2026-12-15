#!/usr/bin/env python3
"""Deduplicate small UI and APRS helpers in generated Aura sources to preserve flash headroom."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "build/aura-fd6818b-port/src"


def edit(rel_path: str, old: str, new: str, label: str) -> None:
    path = ROOT / rel_path
    text = path.read_text()
    if new in text:
        return
    if text.count(old) != 1:
        raise SystemExit(f"apply-flash-dedup: anchor mismatch for {label} in {rel_path}")
    path.write_text(text.replace(old, new, 1))


def edit_any(rel_path: str, olds: list[str], new: str, label: str) -> None:
    path = ROOT / rel_path
    text = path.read_text()
    if new in text:
        return
    for old in olds:
        if text.count(old) == 1:
            path.write_text(text.replace(old, new, 1))
            return
    raise SystemExit(f"apply-flash-dedup: anchor mismatch for {label} in {rel_path}")


def main() -> None:
    edit(
        "app/mod.rs",
        """    pub fn poll_aprs_call_timeout(&mut self) {
        if self.mode == Mode::Settings
            && self.settings_ui.editing
            && self.settings_ui.group.is_some()
            && self.current_setting_item() == settings::SettingItem::AprsCall
        {
            self.settings_ui.aprs_call_edit.tick();
        }
    }

    pub fn poll_aprs_dev_name_timeout(&mut self) {
        if self.mode == Mode::Settings
            && self.settings_ui.editing
            && self.settings_ui.group.is_some()
            && self.current_setting_item() == settings::SettingItem::AprsDevName
        {
            self.settings_ui.aprs_dev_name_edit.tick();
        }
    }

    pub fn poll_aprs_comment_timeout(&mut self) {
        if self.mode == Mode::Settings
            && self.settings_ui.editing
            && self.settings_ui.group.is_some()
            && self.current_setting_item() == settings::SettingItem::AprsComment
        {
            self.settings_ui.aprs_comment_edit.tick();
        }
    }""",
        """    #[inline(never)]
    fn poll_aprs_edit_timeout(&mut self, expected: settings::SettingItem) {
        if self.mode == Mode::Settings
            && self.settings_ui.editing
            && self.settings_ui.group.is_some()
            && self.current_setting_item() == expected
        {
            match expected {
                settings::SettingItem::AprsCall => self.settings_ui.aprs_call_edit.tick(),
                settings::SettingItem::AprsDevName => self.settings_ui.aprs_dev_name_edit.tick(),
                settings::SettingItem::AprsComment => self.settings_ui.aprs_comment_edit.tick(),
                _ => {}
            }
        }
    }

    pub fn poll_aprs_call_timeout(&mut self) {
        self.poll_aprs_edit_timeout(settings::SettingItem::AprsCall);
    }

    pub fn poll_aprs_dev_name_timeout(&mut self) {
        self.poll_aprs_edit_timeout(settings::SettingItem::AprsDevName);
    }

    pub fn poll_aprs_comment_timeout(&mut self) {
        self.poll_aprs_edit_timeout(settings::SettingItem::AprsComment);
    }""",
        "poll_aprs_edit_timeout",
    )

    edit_any(
        "app/settings_ops.rs",
        [
            """            if app.settings_ui.is_editing(index) {
                match item {
                    SettingItem::AprsLat => {
                        app.settings_ui.aprs_lat_input.write_display(2, w);
                        let _ = ui_out!(
                            w,
                            "{}",
                            if app.settings_ui.aprs_lat_neg { "S" } else { "N" }
                        );
                    }
                    _ /* AprsLon */ => {
                        app.settings_ui.aprs_lon_input.write_display(3, w);
                        let _ = ui_out!(
                            w,
                            "{}",
                            if app.settings_ui.aprs_lon_neg { "W" } else { "E" }
                        );
                    }
                }
            }""",
            """            if app.settings_ui.is_editing(index) {
                match item {
                    SettingItem::AprsLat => {
                        app.settings_ui.aprs_lat_input.write_display(2, w);
                        let _ = write!(
                            w,
                            "{}",
                            if app.settings_ui.aprs_lat_neg { "S" } else { "N" }
                        );
                    }
                    _ /* AprsLon */ => {
                        app.settings_ui.aprs_lon_input.write_display(3, w);
                        let _ = write!(
                            w,
                            "{}",
                            if app.settings_ui.aprs_lon_neg { "W" } else { "E" }
                        );
                    }
                }
            }""",
        ],
        """            if app.settings_ui.is_editing(index) {
                let suffix = if item == SettingItem::AprsLat {
                    app.settings_ui.aprs_lat_input.write_display(2, w);
                    if app.settings_ui.aprs_lat_neg { "S" } else { "N" }
                } else {
                    app.settings_ui.aprs_lon_input.write_display(3, w);
                    if app.settings_ui.aprs_lon_neg { "W" } else { "E" }
                };
                let _ = w.write_str(suffix);
            }""",
        "aprs_lat_lon_hemi",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AprsDevName => {
            if app.settings_ui.is_editing(index) {
                write_name_plain(&app.settings_ui.aprs_dev_name_edit.buf, w);
            } else {
                let name = &app.settings.aprs_dev_name;
                let end = name.iter().position(|&b| b == 0).unwrap_or(name.len());
                for &b in &name[..end] {
                    let _ = w.write_char(if b == 0 || b == 0xFF { ' ' } else { b as char });
                }
            }
        }
        SettingItem::AprsComment => {
            if app.settings_ui.is_editing(index) {
                write_name_plain(&app.settings_ui.aprs_comment_edit.buf, w);
            } else {
                let comment = &app.settings.aprs_custom_comment;
                let end = comment
                    .iter()
                    .position(|&b| b == 0)
                    .unwrap_or(comment.len());
                // Truncate to avoid overlapping the label in the list view
                let n = end.min(10);
                for &b in &comment[..n] {
                    let _ = w.write_char(if b == 0 || b == 0xFF { ' ' } else { b as char });
                }
            }
        }""",
        """        SettingItem::AprsDevName => {
            if app.settings_ui.is_editing(index) {
                write_name_plain(&app.settings_ui.aprs_dev_name_edit.buf, w);
            } else {
                write_cstr_truncated(&app.settings.aprs_dev_name, usize::MAX, w);
            }
        }
        SettingItem::AprsComment => {
            if app.settings_ui.is_editing(index) {
                write_name_plain(&app.settings_ui.aprs_comment_edit.buf, w);
            } else {
                // Truncate to avoid overlapping the label in the list view
                write_cstr_truncated(&app.settings.aprs_custom_comment, 10, w);
            }
        }""",
        "write_cstr_truncated_callers",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Tdr
        | SettingItem::BusyLock
        | SettingItem::TxForbid
        | SettingItem::Beep
        | SettingItem::ActionBeep
        | SettingItem::Tail
        | SettingItem::BootSnd => {""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Tdr
        | SettingItem::BusyLock
        | SettingItem::TxForbid
        | SettingItem::Beep
        | SettingItem::ActionBeep
        | SettingItem::Tail
        | SettingItem::BootSnd
        | SettingItem::Vox => {""",
        "vox_on_off_merge_arm",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Vox => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }
        #[cfg(not(k6_settings_page))]""",
        """        #[cfg(not(k6_settings_page))]""",
        "vox_on_off_drop_dup",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Rit => {
            let hz = current_value(app, item) * RIT_STEP_HZ;
            let _ = if hz == 0 {
                w.write_str("0Hz")
            } else {
                { signed_field(w,hz,true); w.write_str("Hz") }
            };
        }""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Rit => {
            let hz = current_value(app, item) * RIT_STEP_HZ;
            signed_field(w, hz, hz != 0);
            let _ = w.write_str("Hz");
        }""",
        "rit_signed_field_direct",
    )

    if "| SettingItem::Abr =>" not in (ROOT / "app/settings_ops.rs").read_text():
        edit(
            "app/settings_ops.rs",
            """        #[cfg(not(k6_settings_page))]
        SettingItem::AutoLk => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "5S",
                    2 => "10S",
                    3 => "15S",
                    _ => "OFF",
                });
        }""",
            """        #[cfg(not(k6_settings_page))]
        SettingItem::AutoLk | SettingItem::Abr => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "5S",
                    2 => "10S",
                    3 => "15S",
                    4 => "20S",
                    _ => "OFF",
                });
        }""",
            "autolk_abr_merge_arm",
        )

        edit(
            "app/settings_ops.rs",
            """        #[cfg(not(k6_settings_page))]
        SettingItem::Abr => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "5S",
                    2 => "10S",
                    3 => "15S",
                    4 => "20S",
                    _ => "OFF",
                });
        }
        #[cfg(not(k6_settings_page))]""",
            """        #[cfg(not(k6_settings_page))]""",
            "autolk_abr_drop_dup",
        )

    settings_ops_path = ROOT / "app/settings_ops.rs"
    settings_ops_text = settings_ops_path.read_text()
    helper = """
#[inline(never)]
fn write_cstr_truncated(bytes: &[u8], max_len: usize, w: &mut dyn Write) {
    let end = bytes.iter().position(|&b| b == 0).unwrap_or(bytes.len()).min(max_len);
    for &b in &bytes[..end] {
        let _ = w.write_char(if b == 0 || b == 0xFF { ' ' } else { b as char });
    }
}
"""
    if "fn write_cstr_truncated(" not in settings_ops_text:
        settings_ops_path.write_text(settings_ops_text + helper)

    standby_path = ROOT / "ui/standby.rs"
    if "draw_flat_widget" in standby_path.read_text():
        edit(
            "ui/standby.rs",
            """                0=>{if app.master_index()==side{
                    if theme.marker.iter().any(|&b|b!=0){designer_bitmap(lcd,&theme.marker,7,Point::new(x,y));}
                    else{designer_small(lcd,">",p);}
                }}""",
            """                0=>{if app.master_index()==side{
                    if theme.marker!=[0;8]{designer_bitmap(lcd,&theme.marker,7,Point::new(x,y));}
                    else{designer_small(lcd,">",p);}
                }}""",
            "theme_marker_check",
        )

        edit_any(
            "ui/standby.rs",
            [
                """            let over=app.s_meter_over_s9_dbm();
            if over>0 {ui_buf_out!(line,"{}dBm +{}",app.rssi_dbm(),over).ok();}
            else {ui_buf_out!(line,"{}dBm S{}",app.rssi_dbm(),app.s_meter_s_number()).ok();}""",
                """            let over=app.s_meter_over_s9_dbm();
            if over>0 {write!(line,"{}dBm +{}",app.rssi_dbm(),over).ok();}
            else {write!(line,"{}dBm S{}",app.rssi_dbm(),app.s_meter_s_number()).ok();}""",
            ],
            """            let over=app.s_meter_over_s9_dbm();
            let (tag,val)=if over>0 {("+",i32::from(over))} else {("S",i32::from(app.s_meter_s_number()))};
            ui_buf_out!(line,"{}dBm {}{}",app.rssi_dbm(),tag,val).ok();""",
            "designer_s_meter_merge",
        )

        edit_any(
            "ui/standby.rs",
            [
                """                2=>{
                    if app.side_is_channel_mode(side){ui_buf_out!(line,"M{}",app.side_channel_num(side)).ok();}
                    else{ui_buf_out!(line,"VFO").ok();}
                    designer_small(lcd,line.as_str(),p);
                }""",
                """                2=>{
                    if app.side_is_channel_mode(side){write!(line,"M{}",app.side_channel_num(side)).ok();}
                    else{write!(line,"VFO").ok();}
                    designer_small(lcd,line.as_str(),p);
                }""",
            ],
            """                2=>{
                    if app.side_is_channel_mode(side){
                        ui_buf_out!(line,"M{}",app.side_channel_num(side)).ok();
                        designer_small(lcd,line.as_str(),p);
                    } else {
                        designer_small(lcd,"VFO",p);
                    }
                }""",
            "designer_vfo_literal",
        )

    designer_path = ROOT / "ui/designer.rs"
    if designer_path.exists():
        edit_any(
            "ui/designer.rs",
            [
                """        if !NAME_VALID {let _=w.write_str("FACTORY");}
        else if NAME_LEN!=0 {
            let bytes=&*core::ptr::addr_of!(NAME);
            if let Ok(label)=crate::out::display_text(&bytes[..usize::from(NAME_LEN)]) {
                let _=w.write_str(label);
            } else {let _=ui_out!(w,"SLOT {}",slot);}
        } else {let _=ui_out!(w,"SLOT {}",slot);}""",
                """        if !NAME_VALID {let _=w.write_str("FACTORY");}
        else if NAME_LEN!=0 {
            let bytes=&*core::ptr::addr_of!(NAME);
            if let Ok(label)=crate::out::display_text(&bytes[..usize::from(NAME_LEN)]) {
                let _=w.write_str(label);
            } else {let _=write!(w,"SLOT {}",slot);}
        } else {let _=write!(w,"SLOT {}",slot);}""",
            ],
            """        if !NAME_VALID {let _=w.write_str("FACTORY");}
        else {
            let label = if NAME_LEN != 0 {
                let bytes = &*core::ptr::addr_of!(NAME);
                crate::out::display_text(&bytes[..usize::from(NAME_LEN)]).ok()
            } else { None };
            if let Some(label) = label { let _ = w.write_str(label); }
            else { let _ = ui_out!(w, "SLOT {}", slot); }
        }""",
            "designer_slot_merge",
        )
        edit(
            "ui/designer.rs",
            """                // Load the immutable descriptor table and optional font once.
                for (i,chunk) in (&mut *core::ptr::addr_of_mut!(RECORDS))[..if t.separate_names {170}else{160}].chunks_mut(40).enumerate(){
                    if !read(app,slot,t.flat_offset+i as u16*40,chunk){CACHED=None;break;}
                }
                if t.font_offset!=0 && CACHED.is_some(){
                    for (i,chunk) in (&mut *core::ptr::addr_of_mut!(FONT)).chunks_mut(44).enumerate(){
                        if !read(app,slot,t.font_offset+i as u16*44,chunk){CACHED=None;break;}
                    }
                }""",
            """                fn read_table(app: &mut App, slot: u32, base_off: u16, buf: &mut [u8], step: usize) -> bool {
                    for (i, chunk) in buf.chunks_mut(step).enumerate() {
                        if !read(app, slot, base_off + (i * step) as u16, chunk) { return false; }
                    }
                    true
                }
                if !read_table(app, slot, t.flat_offset, &mut (&mut *core::ptr::addr_of_mut!(RECORDS))[..if t.separate_names {170} else {160}], 40)
                    || (t.font_offset != 0 && !read_table(app, slot, t.font_offset, &mut *core::ptr::addr_of_mut!(FONT), 44))
                {
                    CACHED = None;
                }""",
            "designer_read_table",
        )


if __name__ == "__main__":
    main()
