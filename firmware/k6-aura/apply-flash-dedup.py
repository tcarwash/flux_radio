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
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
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
        """        SettingItem::AprsDevName => write_aprs_opt(app.settings_ui.is_editing(index), &app.settings_ui.aprs_dev_name_edit.buf, &app.settings.aprs_dev_name, usize::MAX, w),
        SettingItem::AprsComment => write_aprs_opt(app.settings_ui.is_editing(index), &app.settings_ui.aprs_comment_edit.buf, &app.settings.aprs_custom_comment, 10, w),""",
        "write_cstr_truncated_callers",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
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
        | SettingItem::AprsDevInfo
        | SettingItem::AprsBatVolt
        | SettingItem::Vox => {""",
        "vox_on_off_merge_arm",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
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
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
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
            """            format_rssi_line(app, &mut line);""",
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
                        line.write_char('M').ok();
                        super::decimal_field(&mut line,app.side_channel_num(side) as u32,1,b'0');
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
            else { let _ = w.write_str("SLOT "); crate::ui::decimal_field(w, slot, 1, b'0'); }
        }""",
            "designer_slot_merge",
        )
        designer_text = designer_path.read_text()
        if "fn read_table(" not in designer_text or "theme_reader::FLAT_OFF" not in designer_text:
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


    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """            match sub {
                SubAudio::None => {
                    let _ = w.write_str("OFF");
                }
                SubAudio::Ctcss(hz) => {
                    let _ = { decimal_pair(w,(hz/10) as u32,(hz%10) as u32,1); w.write_str("Hz") };
                }
                SubAudio::Dcs { code, inverted } => {
                    let _ = ui_out!(w, "D{:03o}{}", code, if inverted { "I" } else { "N" });
                }
            }""",
        """            write_subaudio(w, sub);""",
        "settings_write_subaudio_call",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """pub(super) fn current_value(""",
        """#[inline(never)]
pub(crate) fn write_subaudio(w: &mut dyn core::fmt::Write, sub: crate::device::radio::SubAudio) {
    use crate::device::radio::SubAudio;
    match sub {
        SubAudio::None => { let _ = w.write_str("OFF"); }
        SubAudio::Ctcss(hz) => { let _ = { decimal_pair(w, (hz / 10) as u32, (hz % 10) as u32, 1); w.write_str("Hz") }; }
        SubAudio::Dcs { code, inverted } => {
            let _ = w.write_char('D');
            for s in [6u8, 3, 0] { let _ = w.write_char((b'0' + ((code >> s) & 7) as u8) as char); }
            let _ = w.write_str(if inverted { "I" } else { "N" });
        }
    }
}

#[inline(never)]
fn write_aprs_opt(editing: bool, edit_buf: &[u8], saved: &[u8], max_saved: usize, w: &mut dyn Write) {
    if editing { crate::app::name_edit::write_name_slice(edit_buf, w); }
    else { write_cstr_truncated(saved, max_saved, w); }
}

#[inline(never)]
pub(crate) fn write_power(w: &mut dyn Write, p: Power) {
    let _ = w.write_str(match p {
        Power::High => "HIGH",
        Power::Low => "LOW",
        #[cfg(k6_el_power)]
        Power::ExtraLow => "EL",
        Power::Mid => "MID",
    });
}

#[inline(never)]
pub(crate) fn write_on_off(w: &mut dyn Write, on: bool) {
    let _ = w.write_str(if on { "ON" } else { "OFF" });
}

pub(super) fn current_value(""",
        "settings_write_subaudio_fn",
    )

    edit(
        "app/chanmgr.rs",
        """            match sub {
                SubAudio::None => {
                    let _ = ui_out!(w, "OFF");
                }
                SubAudio::Ctcss(hz) => {
                    let _ = ui_out!(w, "{}.{}Hz", hz / 10, hz % 10);
                }
                SubAudio::Dcs { code, inverted } => {
                    let _ = ui_out!(w, "D{:03o}{}", code, if inverted { "I" } else { "N" });
                }
            }""",
        """            crate::app::settings_ops::write_subaudio(w, sub);""",
        "chanmgr_write_subaudio_call",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """fn decimal_pair(w:&mut dyn Write,a:u32,b:u32,digits:usize) {""",
        """pub(crate) fn decimal_pair(w:&mut dyn Write,a:u32,b:u32,digits:usize) {""",
        "pub_decimal_pair",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/chanmgr.rs",
        """        Field::Freq => {
            let hz = edit.working.rx_freq_deci_hz() * 10;
            let _ = ui_out!(w, "{}.{:05}", hz / 1_000_000, (hz % 1_000_000) / 10);
        }
        Field::Sftd => {
            let _ = ui_out!(
                w,
                "{}",
                match edit.sftd {
                    1 => "+",
                    2 => "-",
                    _ => "OFF",
                }
            );
        }
        Field::Offset => {
            let hz = edit.offset_hz;
            let _ = ui_out!(w, "{}.{:04}", hz / 1_000_000, (hz % 1_000_000) / 100);
        }""",
        """        Field::Freq => {
            let hz = edit.working.rx_freq_deci_hz() * 10;
            crate::app::settings_ops::decimal_pair(w, hz / 1_000_000, (hz % 1_000_000) / 10, 5);
        }
        Field::Sftd => {
            let _ = w.write_str(match edit.sftd {
                1 => "+",
                2 => "-",
                _ => "OFF",
            });
        }
        Field::Offset => {
            let hz = edit.offset_hz;
            crate::app::settings_ops::decimal_pair(w, hz / 1_000_000, (hz % 1_000_000) / 100, 4);
        }""",
        "chanmgr_freq_sftd_offset",
    )

    edit(
        "app/chanmgr.rs",
        """        Field::Power => {
            let _ = ui_out!(
                w,
                "{}",
                match power_from_raw(edit.working.tx_power) {
                    Power::High => "HIGH",
                    Power::Low => "LOW",
                    #[cfg(k6_el_power)]
                    Power::ExtraLow => "EL",
                    Power::Mid => "MID",
                }
            );
        }
        Field::Wn => {
            let _ = ui_out!(
                w,
                "{}",
                if current_value(edit, field) != 0 {
                    "NARROW"
                } else {
                    "WIDE"
                }
            );
        }
        Field::ScanAdd | Field::BusyLock => {
            let _ = ui_out!(
                w,
                "{}",
                if current_value(edit, field) != 0 {
                    "ON"
                } else {
                    "OFF"
                }
            );
        }
        Field::Name => {
            let _ = ui_out!(w, "{}", channel_name_str(&edit.working.name));
        }
        Field::Save => {}
        Field::Delete => {
            if edit.is_editing(index) {
                let _ = ui_out!(w, "Sure? MENU");
            }
        }""",
        """        Field::Power => crate::app::settings_ops::write_power(w, power_from_raw(edit.working.tx_power)),
        Field::Wn => {
            let _ = w.write_str(if current_value(edit, field) != 0 { "NARROW" } else { "WIDE" });
        }
        Field::ScanAdd | Field::BusyLock => crate::app::settings_ops::write_on_off(w, current_value(edit, field) != 0),
        Field::Name => {
            let _ = w.write_str(channel_name_str(&edit.working.name));
        }
        Field::Save => {}
        Field::Delete => {
            if edit.is_editing(index) {
                let _ = w.write_str("Sure? MENU");
            }
        }""",
        "chanmgr_plain_write_str",
    )

    edit(
        "app/chanmgr.rs",
        """            let _ = ui_out!(w, "+ NEW");""",
        """            let _ = w.write_str("+ NEW");""",
        "chanmgr_new_str",
    )

    edit(
        "app/chanmgr.rs",
        """        let _ = ui_out!(w, "{}", field_at(index).label());""",
        """        let _ = w.write_str(field_at(index).label());""",
        "chanmgr_label_str",
    )

    edit(
        "app/chanmgr.rs",
        """            let _ = ui_out!(w, "NEW");""",
        """            let _ = w.write_str("NEW");""",
        "chanmgr_title_new_str",
    )

    edit(
        "ui/fm.rs",
        """    fn label(&mut self, index: usize, w: &mut dyn core::fmt::Write) {
        let _ = ui_out!(w, "{}", CHANNEL_LABELS[index]);
    }

    fn value(&mut self, index: usize, w: &mut dyn core::fmt::Write) -> bool {
        match self.0.fm_channel_freq_at(index) {
            Some(deci_mhz) => {
                let _ = ui_out!(w, "{}.{}", deci_mhz / 10, deci_mhz % 10);
            }
            None => {
                let _ = ui_out!(w, "EMPTY");
            }
        }""",
        """    fn label(&mut self, index: usize, w: &mut dyn core::fmt::Write) {
        let _ = w.write_str("CH ");
        super::decimal_field(w, (index + 1) as u32, 2, b'0');
    }

    fn value(&mut self, index: usize, w: &mut dyn core::fmt::Write) -> bool {
        match self.0.fm_channel_freq_at(index) {
            Some(deci_mhz) => {
                crate::app::settings_ops::decimal_pair(w, (deci_mhz / 10) as u32, (deci_mhz % 10) as u32, 1);
            }
            None => {
                let _ = w.write_str("EMPTY");
            }
        }""",
        "ui_fm_write_str",
    )

    edit(
        "app/input.rs",
        """    /// The full `N`-digit decimal value, untyped trailing digits as `0`.
    pub(crate) fn value(&self) -> u32 {
        let mut v: u32 = 0;
        for i in 0..N {
            let d = if i < self.len {
                self.digits[i] as u32
            } else {
                0
            };
            v = v * 10 + d;
        }
        v
    }
    /// `int_digits` is how many leading digits sit before the decimal point.
    pub(crate) fn write_display(&self, int_digits: usize, w: &mut dyn core::fmt::Write) {
        for i in 0..N {
            if i == int_digits {
                let _ = w.write_char('.');
            }
            if i < self.len {
                let _ = ui_out!(w, "{}", self.digits[i]);
            } else {
                let _ = w.write_char('-');
            }
        }
    }""",
        """    /// The full `N`-digit decimal value, untyped trailing digits as `0`.
    pub(crate) fn value(&self) -> u32 {
        eval_digits(&self.digits, self.len)
    }
    /// `int_digits` is how many leading digits sit before the decimal point.
    pub(crate) fn write_display(&self, int_digits: usize, w: &mut dyn core::fmt::Write) {
        write_digits(&self.digits, self.len, int_digits, w);
    }""",
        "digit_input_delegates",
    )

    edit(
        "app/input.rs",
        """/// Fixed-width decimal digit accumulator, `N` digits total.""",
        """#[inline(never)]
fn eval_digits(digits: &[u8], len: usize) -> u32 {
    let mut v: u32 = 0;
    for (i, &d) in digits.iter().enumerate() {
        v = v * 10 + if i < len { d as u32 } else { 0 };
    }
    v
}

#[inline(never)]
fn write_digits(digits: &[u8], len: usize, int_digits: usize, w: &mut dyn core::fmt::Write) {
    for (i, &d) in digits.iter().enumerate() {
        if i == int_digits { let _ = w.write_char('.'); }
        let _ = w.write_char(if i < len { (b'0' + d) as char } else { '-' });
    }
}

/// Fixed-width decimal digit accumulator, `N` digits total.""",
        "digit_input_helpers",
    )

    edit(
        "app/keys.rs",
        """fn dispatch_offset_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    if ev.kind != KeyEventKind::Single {
        return;
    }
    if let Some(digit) = digit_value(ev.key) {
        app.settings_ui.offset_input.push(digit);
        if app.settings_ui.offset_input.is_full() {
            commit_offset_input(app, syst);
        }
        return;
    }
    match ev.key {
        KeyId::Menu => commit_offset_input(app, syst),
        KeyId::Exit if app.settings_ui.offset_input.is_empty() => {
            app.settings_ui.editing = false;
        }
        KeyId::Exit => app.settings_ui.offset_input.backspace(),
        _ => {}
    }
}

fn commit_offset_input(app: &mut App, syst: &mut SYST) {
    if !app.settings_ui.offset_input.is_empty() {
        let hz = app.settings_ui.offset_input.value() * 100;
        settings_ops::apply(app, syst, settings::SettingItem::Offse, hz as i32);
        app.save_settings();
    }
    app.settings_ui.offset_input.clear();
    app.settings_ui.editing = false;
}

fn dispatch_battery_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    if ev.kind != KeyEventKind::Single {
        return;
    }
    if let Some(digit) = digit_value(ev.key) {
        app.settings_ui.battery_input.push(digit);
        if app.settings_ui.battery_input.is_full() {
            commit_battery_input(app, syst);
        }
        return;
    }
    match ev.key {
        KeyId::Menu => commit_battery_input(app, syst),
        KeyId::Exit if app.settings_ui.battery_input.is_empty() => {
            app.settings_ui.editing = false;
        }
        KeyId::Exit => app.settings_ui.battery_input.backspace(),
        _ => {}
    }
}""",
        """#[inline(never)]
fn digit_input_ev(digits: &mut [u8], len: &mut usize, ev: KeyEvent, auto_full: bool) -> u8 {
    if ev.kind != KeyEventKind::Single { return 0; }
    if let Some(d) = digit_value(ev.key) {
        if *len < digits.len() { digits[*len] = d; *len += 1; }
        return if auto_full && *len == digits.len() { 1 } else { 0 };
    }
    match ev.key {
        KeyId::Menu => 1,
        KeyId::Asterisk => 3,
        KeyId::Exit if *len == 0 => 2,
        KeyId::Exit => { *len -= 1; 0 }
        _ => 0,
    }
}

fn dispatch_offset_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    dispatch_num_setting(app, syst, ev, 0);
}

fn commit_offset_input(app: &mut App, syst: &mut SYST) {
    if !app.settings_ui.offset_input.is_empty() {
        let hz = app.settings_ui.offset_input.value() * 100;
        settings_ops::apply(app, syst, settings::SettingItem::Offse, hz as i32);
        app.save_settings();
    }
    app.settings_ui.offset_input.clear();
    app.settings_ui.editing = false;
}

fn dispatch_battery_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    dispatch_num_setting(app, syst, ev, 1);
}

#[inline(never)]
fn dispatch_num_setting(app: &mut App, syst: &mut SYST, ev: KeyEvent, which: u8) {
    // one borrow: the Sotto lab build wraps settings_ui, so its fields can't be borrowed apart through app
    let ui: &mut settings::SettingsUi = &mut app.settings_ui;
    let act = match which {
        0 => digit_input_ev(&mut ui.offset_input.digits, &mut ui.offset_input.len, ev, true),
        1 => digit_input_ev(&mut ui.battery_input.digits, &mut ui.battery_input.len, ev, true),
        _ => digit_input_ev(&mut ui.aprs_freq_input.digits, &mut ui.aprs_freq_input.len, ev, true),
    };
    if act == 1 {
        match which {
            0 => commit_offset_input(app, syst),
            1 => commit_battery_input(app, syst),
            _ => commit_aprs_freq_input(app, syst),
        }
    } else if act == 2 {
        app.settings_ui.editing = false;
    }
}""",
        "digit_input_ev_offset_batt",
    )

    edit(
        "app/keys.rs",
        """/// Handle digit input for APRS TX frequency (XXX.XXX MHz).
fn dispatch_aprs_freq_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    if ev.kind != KeyEventKind::Single {
        return;
    }
    if let Some(digit) = digit_value(ev.key) {
        app.settings_ui.aprs_freq_input.push(digit);
        if app.settings_ui.aprs_freq_input.is_full() {
            commit_aprs_freq_input(app, syst);
        }
        return;
    }
    match ev.key {
        KeyId::Menu => commit_aprs_freq_input(app, syst),
        KeyId::Exit if app.settings_ui.aprs_freq_input.is_empty() => {
            app.settings_ui.editing = false;
        }
        KeyId::Exit => app.settings_ui.aprs_freq_input.backspace(),
        _ => {}
    }
}""",
        """/// Handle digit input for APRS TX frequency (XXX.XXX MHz).
fn dispatch_aprs_freq_input(app: &mut App, syst: &mut SYST, ev: KeyEvent) {
    dispatch_num_setting(app, syst, ev, 2);
}""",
        "digit_input_ev_aprs_freq",
    )

    edit(
        "app/keys.rs",
        """fn dispatch_aprs_coord_input(app: &mut App, syst: &mut SYST, ev: KeyEvent, is_lat: bool) {
    if ev.kind != KeyEventKind::Single {
        return;
    }
    if let Some(digit) = digit_value(ev.key) {
        if is_lat {
            app.settings_ui.aprs_lat_input.push(digit);
        } else {
            app.settings_ui.aprs_lon_input.push(digit);
        }
        return;
    }
    match ev.key {
        KeyId::Asterisk => {
            if is_lat {
                app.settings_ui.aprs_lat_neg = !app.settings_ui.aprs_lat_neg;
            } else {
                app.settings_ui.aprs_lon_neg = !app.settings_ui.aprs_lon_neg;
            }
        }
        KeyId::Menu => commit_aprs_coord_input(app, syst, is_lat),
        KeyId::Exit => {
            if is_lat {
                if app.settings_ui.aprs_lat_input.is_empty() {
                    app.settings_ui.editing = false;
                } else {
                    app.settings_ui.aprs_lat_input.backspace();
                }
            } else if app.settings_ui.aprs_lon_input.is_empty() {
                app.settings_ui.editing = false;
            } else {
                app.settings_ui.aprs_lon_input.backspace();
            }
        }
        _ => {}
    }
}""",
        """fn dispatch_aprs_coord_input(app: &mut App, syst: &mut SYST, ev: KeyEvent, is_lat: bool) {
    let act = if is_lat {
        let inp = &mut app.settings_ui.aprs_lat_input;
        digit_input_ev(&mut inp.digits, &mut inp.len, ev, false)
    } else {
        let inp = &mut app.settings_ui.aprs_lon_input;
        digit_input_ev(&mut inp.digits, &mut inp.len, ev, false)
    };
    if act == 1 { commit_aprs_coord_input(app, syst, is_lat); }
    else if act == 2 { app.settings_ui.editing = false; }
    else if act == 3 {
        if is_lat { app.settings_ui.aprs_lat_neg = !app.settings_ui.aprs_lat_neg; }
        else { app.settings_ui.aprs_lon_neg = !app.settings_ui.aprs_lon_neg; }
    }
}""",
        "digit_input_ev_aprs_coord",
    )

    edit(
        "app/name_edit.rs",
        """pub(crate) fn write_name_plain<const N: usize>(buf: &[u8; N], w: &mut dyn core::fmt::Write) {
    for &b in buf {
        let ch = if b == 0 || b == 0xFF { ' ' } else { b as char };
        let _ = w.write_char(ch);
    }
}""",
        """#[inline(never)]
pub(crate) fn write_name_slice(buf: &[u8], w: &mut dyn core::fmt::Write) {
    for &b in buf {
        let ch = if b == 0 || b == 0xFF { ' ' } else { b as char };
        let _ = w.write_char(ch);
    }
}

pub(crate) fn write_name_plain<const N: usize>(buf: &[u8; N], w: &mut dyn core::fmt::Write) {
    write_name_slice(buf, w);
}""",
        "name_edit_write_plain_slice",
    )

    edit(
        "ui/standby.rs",
        """        if pos == 3 {
            ui_buf_out!(buf, ".").ok();
        }
        if pos < len {
            super::decimal_field(&mut buf,app.freq_input_digit(pos) as u32,1,b'0');
        } else {
            ui_buf_out!(buf, "-").ok();
        }""",
        """        if pos == 3 {
            buf.write_char('.').ok();
        }
        if pos < len {
            buf.write_char((b'0' + app.freq_input_digit(pos)) as char).ok();
        } else {
            buf.write_char('-').ok();
        }""",
        "standby_freq_input_chars",
    )

    edit(
        "ui/standby.rs",
        """    ui_buf_out!(buf, "M").ok();
    for pos in 0..3usize {
        if pos + len < 3 {
            ui_buf_out!(buf, "-").ok();
        } else {
            ui_buf_out!(buf, "{}", app.freq_input_digit(pos + len - 3)).ok();
        }
    }""",
        """    buf.write_char('M').ok();
    for pos in 0..3usize {
        let ch = if pos + len < 3 { '-' } else { (b'0' + app.freq_input_digit(pos + len - 3)) as char };
        buf.write_char(ch).ok();
    }""",
        "standby_chan_input_chars",
    )

    edit(
        "ui/standby.rs",
        """    ui_buf_out!(buf, ">").ok();
    for pos in 0..cap {
        if pos < len {
            ui_buf_out!(buf, "{}", dtmf_char(app.dtmf_dial_digit(pos))).ok();
        } else {
            ui_buf_out!(buf, "-").ok();
        }
    }""",
        """    buf.write_char('>').ok();
    for pos in 0..cap {
        let ch = if pos < len { dtmf_char(app.dtmf_dial_digit(pos)) } else { '-' };
        buf.write_char(ch).ok();
    }""",
        "standby_dtmf_input_chars",
    )

    edit(
        "ui/standby.rs",
        """            } else {
                ui_buf_out!(chan_label, "VFO").ok();
            }""",
        """            } else {
                chan_label.write_str("VFO").ok();
            }""",
        "standby_vfo_str",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """                0 => { let _ = ui_out!(w, "FLUX {}", FIRMWARE_VERSION); }""",
        """                0 => { let _ = w.write_str("FLUX "); let _ = w.write_str(FIRMWARE_VERSION); }""",
        "settings_info_flux_ver",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """                let _ = ui_out!(
                    w,
                    "{}{}*{:02}.{:02}'",
                    if neg { "-" } else { "" },
                    deg,
                    min,
                    min_frac,
                );""",
        """                if neg { let _ = w.write_str("-"); }
                crate::ui::decimal_field(w, deg as u32, 1, b'0');
                let _ = w.write_str("*");
                decimal_pair(w, min as u32, min_frac as u32, 2);
                let _ = w.write_str("'");""",
        "settings_aprs_latlon_fmt",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """                _ => { let _ = ui_out!(w, "{}KB FREE", crate::flux_info::FLASH_FREE_BYTES / 1024); }""",
        """                _ => { crate::ui::decimal_field(w, (crate::flux_info::FLASH_FREE_BYTES / 1024) as u32, 1, b'0'); let _ = w.write_str("KB FREE"); }""",
        "settings_info_free_kb",
    )

    edit(
        "app/name_edit.rs",
        """    pub fn move_cursor(&mut self, left: bool) {
        self.finalize_pending();
        self.cursor = if left {
            self.cursor.saturating_sub(1)
        } else {
            (self.cursor + 1).min(self.max_cursor())
        };
    }

    pub fn backspace(&mut self) {
        self.finalize_pending();
        if self.cursor == 0 {
            return;
        }
        for i in (self.cursor - 1)..(self.buf.len() - 1) {
            self.buf[i] = self.buf[i + 1];
        }
        *self.buf.last_mut().unwrap() = 0;
        self.cursor -= 1;
    }

    /// No-op (returns `false`) when `cursor == N`: buffer is completely
    /// full, there's no slot left to insert into.
    fn insert_at_cursor(&mut self, ch: u8) -> bool {
        if self.cursor >= N {
            return false;
        }
        let last = self.buf.len() - 1;
        for i in (self.cursor..last).rev() {
            self.buf[i + 1] = self.buf[i];
        }
        self.buf[self.cursor] = ch;
        true
    }

    pub fn press_digit(&mut self, digit: u8) {
        let table = KEY_CHARS[digit as usize];
        match self.pending {
            Some((d, idx)) if d == digit => {
                let next = (idx + 1) % table.len();
                self.buf[self.cursor] = table[next];
                self.pending = Some((digit, next));
            }
            _ => {
                self.finalize_pending();
                if self.insert_at_cursor(table[0]) {
                    self.pending = Some((digit, 0));
                }
            }
        }
        self.idle_ticks = 0;
    }""",
        """    pub fn move_cursor(&mut self, left: bool) {
        self.finalize_pending();
        ne_move(&self.buf, &mut self.cursor, left);
    }

    pub fn backspace(&mut self) {
        self.finalize_pending();
        ne_bksp(&mut self.buf, &mut self.cursor);
    }

    pub fn press_digit(&mut self, digit: u8) {
        ne_press(&mut self.buf, &mut self.cursor, &mut self.pending, &mut self.idle_ticks, digit);
    }""",
        "name_edit_delegate_methods",
    )

    edit(
        "app/name_edit.rs",
        """#[inline(never)]
pub(crate) fn write_name_slice""",
        """#[inline(never)]
fn ne_move(buf: &[u8], cursor: &mut usize, left: bool) {
    let max_c = buf.iter().rposition(|&b| b != 0).map_or(0, |p| p + 1);
    *cursor = if left { cursor.saturating_sub(1) } else { (*cursor + 1).min(max_c) };
}

#[inline(never)]
fn ne_bksp(buf: &mut [u8], cursor: &mut usize) {
    if *cursor == 0 { return; }
    for i in (*cursor - 1)..(buf.len() - 1) { buf[i] = buf[i + 1]; }
    if let Some(last) = buf.last_mut() { *last = 0; }
    *cursor -= 1;
}

#[inline(never)]
fn ne_press(
    buf: &mut [u8], cursor: &mut usize, pending: &mut Option<(u8, usize)>, idle_ticks: &mut u16, digit: u8,
) {
    let table = KEY_CHARS[digit as usize];
    match *pending {
        Some((d, idx)) if d == digit => {
            let next = (idx + 1) % table.len();
            buf[*cursor] = table[next];
            *pending = Some((digit, next));
        }
        _ => {
            if pending.take().is_some() { *cursor = (*cursor + 1).min(buf.len()); }
            if *cursor < buf.len() {
                let last = buf.len() - 1;
                for i in (*cursor..last).rev() { buf[i + 1] = buf[i]; }
                buf[*cursor] = table[0];
                *pending = Some((digit, 0));
            }
        }
    }
    *idle_ticks = 0;
}

#[inline(never)]
pub(crate) fn write_name_slice""",
        "name_edit_helpers",
    )

    edit(
        "app/keys.rs",
        """fn commit_aprs_coord_input(app: &mut App, _syst: &mut SYST, is_lat: bool) {
    if is_lat {
        if !app.settings_ui.aprs_lat_input.is_empty() {
            let microdeg = super::ddmm_to_microdeg(app.settings_ui.aprs_lat_input.value(), true);
            let microdeg = if app.settings_ui.aprs_lat_neg {
                -microdeg
            } else {
                microdeg
            };
            app.settings.aprs_lat = microdeg.clamp(-90_00000, 90_00000);
            app.save_settings();
        }
        app.settings_ui.aprs_lat_input.clear();
        app.settings_ui.aprs_lat_neg = false;
    } else {
        if !app.settings_ui.aprs_lon_input.is_empty() {
            let microdeg = super::ddmm_to_microdeg(app.settings_ui.aprs_lon_input.value(), false);
            let microdeg = if app.settings_ui.aprs_lon_neg {
                -microdeg
            } else {
                microdeg
            };
            app.settings.aprs_lon = microdeg.clamp(-180_00000, 180_00000);
            app.save_settings();
        }
        app.settings_ui.aprs_lon_input.clear();
        app.settings_ui.aprs_lon_neg = false;
    }
    app.settings_ui.editing = false;
}""",
        """fn commit_aprs_coord_input(app: &mut App, _syst: &mut SYST, is_lat: bool) {
    let (val, empty, neg, lim) = if is_lat {
        let v = app.settings_ui.aprs_lat_input.value();
        let e = app.settings_ui.aprs_lat_input.is_empty();
        app.settings_ui.aprs_lat_input.clear();
        let n = core::mem::take(&mut app.settings_ui.aprs_lat_neg);
        (v, e, n, 90_00000)
    } else {
        let v = app.settings_ui.aprs_lon_input.value();
        let e = app.settings_ui.aprs_lon_input.is_empty();
        app.settings_ui.aprs_lon_input.clear();
        let n = core::mem::take(&mut app.settings_ui.aprs_lon_neg);
        (v, e, n, 180_00000)
    };
    if !empty {
        let m = super::ddmm_to_microdeg(val, is_lat);
        let m = (if neg { -m } else { m }).clamp(-lim, lim);
        if is_lat { app.settings.aprs_lat = m; } else { app.settings.aprs_lon = m; }
        app.save_settings();
    }
    app.settings_ui.editing = false;
}""",
        "commit_aprs_coord_dedup",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::ChipId => {
            let _ = ui_out!(w, "{:#06X}", app.chip_id());
        }""",
        """        SettingItem::ChipId => {
            let _ = w.write_str("0x");
            let id = app.chip_id();
            for s in [12u8, 8, 4, 0] {
                let d = ((id >> s) & 15) as u8;
                let _ = w.write_char((if d < 10 { b'0' + d } else { b'A' + d - 10 }) as char);
            }
        }""",
        "settings_chip_id_no_fmt",
    )

    edit(
        "app/chanmgr.rs",
        """            if name.is_empty() {
                let _ = ui_out!(w, "CH{:03}", num);
            } else {
                let _ = ui_out!(w, "{}", name);
            }""",
        """            if name.is_empty() {
                let _ = w.write_str("CH");
                crate::ui::decimal_field(w, num as u32, 3, b'0');
            } else {
                let _ = w.write_str(name);
            }""",
        "chanmgr_list_ch_no_fmt",
    )

    edit(
        "app/chanmgr.rs",
        """            let _ = ui_out!(w, "CH{:03}", edit.num);""",
        """            let _ = w.write_str("CH");
            crate::ui::decimal_field(w, edit.num as u32, 3, b'0');""",
        "chanmgr_title_ch_no_fmt",
    )

    edit(
        "app/keys.rs",
        """fn dispatch_aprs_call_input(app: &mut App, _syst: &mut SYST, ev: KeyEvent) {
    let action=aprs_text_event(&mut app.settings_ui.aprs_call_edit,ev);
    if action==1 {commit_aprs_text(&app.settings_ui.aprs_call_edit.buf,&mut app.settings.aprs_callsign,true);app.save_settings();}
    if action!=0 {app.settings_ui.editing=false;}
}
fn dispatch_aprs_dev_name_input(app: &mut App, _syst: &mut SYST, ev: KeyEvent) {
    let action=aprs_text_event(&mut app.settings_ui.aprs_dev_name_edit,ev);
    if action==1 {commit_aprs_text(&app.settings_ui.aprs_dev_name_edit.buf,&mut app.settings.aprs_dev_name,false);app.save_settings();}
    if action!=0 {app.settings_ui.editing=false;}
}
fn dispatch_aprs_comment_input(app: &mut App, _syst: &mut SYST, ev: KeyEvent) {
    let action=aprs_text_event(&mut app.settings_ui.aprs_comment_edit,ev);
    if action==1 {commit_aprs_text(&app.settings_ui.aprs_comment_edit.buf,&mut app.settings.aprs_custom_comment,false);app.save_settings();}
    if action!=0 {app.settings_ui.editing=false;}
}""",
        """fn dispatch_aprs_text(app: &mut App, item: settings::SettingItem, ev: KeyEvent) {
    let action = match item {
        settings::SettingItem::AprsCall => aprs_text_event(&mut app.settings_ui.aprs_call_edit, ev),
        settings::SettingItem::AprsDevName => aprs_text_event(&mut app.settings_ui.aprs_dev_name_edit, ev),
        _ => aprs_text_event(&mut app.settings_ui.aprs_comment_edit, ev),
    };
    if action == 1 {
        match item {
            settings::SettingItem::AprsCall => commit_aprs_text(&app.settings_ui.aprs_call_edit.buf, &mut app.settings.aprs_callsign, true),
            settings::SettingItem::AprsDevName => commit_aprs_text(&app.settings_ui.aprs_dev_name_edit.buf, &mut app.settings.aprs_dev_name, false),
            _ => commit_aprs_text(&app.settings_ui.aprs_comment_edit.buf, &mut app.settings.aprs_custom_comment, false),
        }
        app.save_settings();
    }
    if action != 0 { app.settings_ui.editing = false; }
}""",
        "settings_aprs_text_dispatch_fn",
    )

    edit(
        "ui/standby.rs",
        """            if app.side_is_channel_mode(i) {
                ui_buf_out!(chan_label, "M{}", app.side_channel_num(i)).ok();
            } else {""",
        """            if app.side_is_channel_mode(i) {
                chan_label.write_char('M').ok();
                super::decimal_field(&mut chan_label, app.side_channel_num(i) as u32, 1, b'0');
            } else {""",
        "standby_chan_m_no_fmt",
    )

    edit(
        "app/mod.rs",
        """mod settings_ops;""",
        """pub(crate) mod settings_ops;""",
        "pub_settings_ops_mod",
    )

    edit(
        "app/settings_ops.rs",
        """fn signed_field(w:&mut dyn Write,n:i32,plus:bool) {""",
        """pub(crate) fn signed_field(w:&mut dyn Write,n:i32,plus:bool) {""",
        "pub_signed_field",
    )

    edit(
        "ui/standby.rs",
        """    let dbm = app.rssi_dbm();
    let level = app.s_meter_level();
    let over = app.s_meter_over_s9_dbm();

    let mut line: TextBuf<20> = TextBuf::new();
    if over > 0 {
        ui_buf_out!(line, "{}dBm +{}", dbm, over).ok();
    } else {
        ui_buf_out!(line, "{}dBm S{}", dbm, app.s_meter_s_number()).ok();
    }""",
        """    let level = app.s_meter_level();
    let mut line: TextBuf<20> = TextBuf::new();
    format_rssi_line(app, &mut line);""",
        "standby_s_meter_no_fmt",
    )

    edit(
        "ui/standby.rs",
        """pub(crate) fn draw_s_meter<D>(lcd: &mut D, app: &app::App, row_y: i32)""",
        """#[inline(never)]
fn format_rssi_line(app: &app::App, line: &mut TextBuf<20>) {
    let over = app.s_meter_over_s9_dbm();
    let (tag, val) = if over > 0 { ("+", i32::from(over)) } else { ("S", i32::from(app.s_meter_s_number())) };
    crate::app::settings_ops::signed_field(line, i32::from(app.rssi_dbm()), false);
    line.write_str("dBm ").ok();
    line.write_str(tag).ok();
    super::decimal_field(line, val as u32, 1, b'0');
}

pub(crate) fn draw_s_meter<D>(lcd: &mut D, app: &app::App, row_y: i32)""",
        "standby_format_rssi_fn",
    )

    edit(
        "ui/standby.rs",
        """    ui_buf_out!(
        line,
        "ANI {}{}{}",
        dtmf_char(caller[0]),
        dtmf_char(caller[1]),
        dtmf_char(caller[2])
    )
    .ok();""",
        """    line.write_str("ANI ").ok();
    for &c in &caller[..3] { line.write_char(dtmf_char(c)).ok(); }""",
        "standby_ani_no_fmt",
    )

    standby_tx_timer_text = (ROOT / "ui/standby.rs").read_text()
    if (
        "super::decimal_field(&mut line,(secs / 60)" not in standby_tx_timer_text
        and "super::decimal_field(&mut line,(secs/60)" not in standby_tx_timer_text
    ):
        edit(
            "ui/standby.rs",
            """                let secs=app.tx_elapsed_seconds();
                ui_buf_out!(line,"{:02}:{:02}",secs/60,secs%60).ok();""",
            """                let secs=app.tx_elapsed_seconds();
                super::decimal_field(&mut line,(secs/60) as u32,2,b'0');
                line.write_char(':').ok();
                super::decimal_field(&mut line,(secs%60) as u32,2,b'0');""",
            "standby_tx_timer_no_fmt",
        )

    edit(
        "ui/mod.rs",
        """impl<const N: usize> crate::out::Sink for TextBuf<N> {
    fn bytes(&mut self, bytes: &[u8]) {
        let space = N - self.len;
        let n = bytes.len().min(space);
        self.buf[self.len..self.len + n].copy_from_slice(&bytes[..n]);
        self.len += n;
    }
}""",
        """#[inline(never)]
fn textbuf_bytes(buf: &mut [u8], len: &mut usize, bytes: &[u8]) {
    let space = buf.len().saturating_sub(*len);
    let n = bytes.len().min(space);
    buf[*len..*len + n].copy_from_slice(&bytes[..n]);
    *len += n;
}

impl<const N: usize> crate::out::Sink for TextBuf<N> {
    fn bytes(&mut self, bytes: &[u8]) {
        textbuf_bytes(&mut self.buf, &mut self.len, bytes);
    }
}""",
        "textbuf_bytes_dedup",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AprsCall => {
            if app.settings_ui.is_editing(index) {
                write_name_plain(&app.settings_ui.aprs_call_edit.buf, w);
            } else {
                let call = &app.settings.aprs_callsign;
                let end = call.iter().position(|&b| b == 0).unwrap_or(call.len());
                for &b in &call[..end] {
                    let _ = w.write_char(if b == 0 || b == 0xFF { ' ' } else { b as char });
                }
            }
        }""",
        """        SettingItem::AprsCall => write_aprs_opt(app.settings_ui.is_editing(index), &app.settings_ui.aprs_call_edit.buf, &app.settings.aprs_callsign, usize::MAX, w),""",
        "settings_aprs_call_opt",
    )

    edit(
        "app/name_edit.rs",
        """#[inline(never)]
pub(crate) fn write_name_slice""",
        """#[inline(never)]
pub(crate) fn write_name_slice""",
        "pub_name_slice_noop",
    )

    edit(
        "app/settings_ops.rs",
        """        | SettingItem::AprsDevInfo
        | SettingItem::AprsBatVolt => 1 - cur,""",
        """        | SettingItem::AprsDevInfo
        | SettingItem::AprsBatVolt
        | SettingItem::Vox => 1 - cur,""",
        "settings_adjust_vox_merge",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AutoLk => clamp_step(cur, up, 0, 3),
        SettingItem::Vox => 1 - cur,""",
        """        SettingItem::AutoLk => clamp_step(cur, up, 0, 3),""",
        "settings_adjust_vox_rm",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AprsDevInfo | SettingItem::AprsBatVolt => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }
        SettingItem::AprsDevName =>""",
        """        SettingItem::AprsDevName =>""",
        "settings_val_aprs_bool_rm",
    )

    edit(
        "app/keys.rs",
        """    if app.settings_ui.editing && item == settings::SettingItem::Offse {
        dispatch_offset_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::BattCal {
        dispatch_battery_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsCall {
        dispatch_aprs_call_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsDevName {
        dispatch_aprs_dev_name_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsComment {
        dispatch_aprs_comment_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsFreq {
        dispatch_aprs_freq_input(app, syst, ev);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsLat {
        dispatch_aprs_coord_input(app, syst, ev, true);
        return;
    }
    if app.settings_ui.editing && item == settings::SettingItem::AprsLon {
        dispatch_aprs_coord_input(app, syst, ev, false);
        return;
    }""",
        """    if app.settings_ui.editing {
        match item {
            settings::SettingItem::Offse => { dispatch_offset_input(app, syst, ev); return; }
            settings::SettingItem::BattCal => { dispatch_battery_input(app, syst, ev); return; }
            settings::SettingItem::AprsCall | settings::SettingItem::AprsDevName | settings::SettingItem::AprsComment => { dispatch_aprs_text(app, item, ev); return; }
            settings::SettingItem::AprsFreq => { dispatch_aprs_freq_input(app, syst, ev); return; }
            settings::SettingItem::AprsLat => { dispatch_aprs_coord_input(app, syst, ev, true); return; }
            settings::SettingItem::AprsLon => { dispatch_aprs_coord_input(app, syst, ev, false); return; }
            _ => {}
        }
    }""",
        "dispatch_settings_editing_match",
    )

    edit(
        "ui/standby.rs",
        """pub(super) fn draw_right_aligned<D>(
    lcd: &mut D,
    text: &str,
    font: &embedded_graphics::mono_font::MonoFont,
    y: i32,
) where
    D: DrawTarget<Color = BinaryColor>,
{
    let width = crate::out::display_width(text) as i32 * font.character_size.width as i32;
    let x = 128 - RIGHT_MARGIN - width;
    Text::new(
        text,
        Point::new(x, y),
        MonoTextStyle::new(font, BinaryColor::On),
    )
    .draw(lcd)
    .ok();
}

/// Faux-bold
#[allow(dead_code)]
pub(crate) fn draw_bold<D>(
    lcd: &mut D,
    text: &str,
    pos: Point,
    font: &embedded_graphics::mono_font::MonoFont,
) where
    D: DrawTarget<Color = BinaryColor>,
{
    let style = MonoTextStyle::new(font, BinaryColor::On);
    Text::new(text, pos, style).draw(lcd).ok();
    Text::new(text, pos + Point::new(1, 0), style)
        .draw(lcd)
        .ok();
}

fn draw_right_aligned_bold<D>(
    lcd: &mut D,
    text: &str,
    font: &embedded_graphics::mono_font::MonoFont,
    y: i32,
) where
    D: DrawTarget<Color = BinaryColor>,
{
    let width = crate::out::display_width(text) as i32 * font.character_size.width as i32;
    let x = 128 - RIGHT_MARGIN - width;
    draw_bold(lcd, text, Point::new(x, y), font);
}""",
        """#[inline(never)]
fn draw_right_at<D: DrawTarget<Color = BinaryColor>>(
    lcd: &mut D, text: &str, font: &embedded_graphics::mono_font::MonoFont, y: i32, bold: bool,
) {
    let width = crate::out::display_width(text) as i32 * font.character_size.width as i32;
    let pos = Point::new(128 - RIGHT_MARGIN - width, y);
    let style = MonoTextStyle::new(font, BinaryColor::On);
    Text::new(text, pos, style).draw(lcd).ok();
    if bold { Text::new(text, pos + Point::new(1, 0), style).draw(lcd).ok(); }
}

pub(super) fn draw_right_aligned<D: DrawTarget<Color = BinaryColor>>(
    lcd: &mut D, text: &str, font: &embedded_graphics::mono_font::MonoFont, y: i32,
) { draw_right_at(lcd, text, font, y, false); }

fn draw_right_aligned_bold<D: DrawTarget<Color = BinaryColor>>(
    lcd: &mut D, text: &str, font: &embedded_graphics::mono_font::MonoFont, y: i32,
) { draw_right_at(lcd, text, font, y, true); }""",
        "standby_right_aligned_dedup",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::Wn => {
            app.sides[app.master].cfg.wide_band = v == 0;
            app.commit_side_change(syst);
        }
        SettingItem::TxPr => {
            app.sides[app.master].cfg.power = power_from_raw(v as u8);
            app.commit_side_change(syst);
        }
        SettingItem::RxCts => {
            app.sides[app.master].cfg.subaudio_rx = subaudio_from_index(v);
            app.commit_side_change(syst);
        }
        SettingItem::TxCts => {
            app.sides[app.master].cfg.subaudio_tx = subaudio_from_index(v);
            app.commit_side_change(syst);
        }""",
        """        SettingItem::Wn => app.sides[app.master].cfg.wide_band = v == 0,
        SettingItem::TxPr => app.sides[app.master].cfg.power = power_from_raw(v as u8),
        SettingItem::RxCts => app.sides[app.master].cfg.subaudio_rx = subaudio_from_index(v),
        SettingItem::TxCts => app.sides[app.master].cfg.subaudio_tx = subaudio_from_index(v),""",
        "settings_apply_side_arms",
    )

    edit(
        "app/settings_ops.rs",
        """        _ => {}
    }
}

// UI getters
pub fn value_text_for""",
        """        _ => {}
    }
    if matches!(item, SettingItem::Wn | SettingItem::TxPr | SettingItem::RxCts | SettingItem::TxCts) {
        app.commit_side_change(syst);
    }
}

// UI getters
pub fn value_text_for""",
        "settings_apply_side_commit",
    )

    edit(
        "app/keys.rs",
        """        app.save_settings();
    }
    app.settings_ui.battery_input.clear();
    app.settings_ui.editing = false;
}""",
        """    }
    let ok = !app.settings_ui.battery_input.is_empty() && entered_cv != 0;
    app.settings_ui.battery_input.clear();
    finish_edit(app, ok);
}""",
        "commit_battery_finish_edit",
    )

    edit(
        "app/keys.rs",
        """fn commit_aprs_freq_input(app: &mut App, syst: &mut SYST) {
    if !app.settings_ui.aprs_freq_input.is_empty() {
        let hz = app.settings_ui.aprs_freq_input.value() * 1000;
        let clamped = hz.clamp(100_000_000, 999_999_999);
        settings_ops::apply(app, syst, settings::SettingItem::AprsFreq, clamped as i32);
        app.save_settings();
    }
    app.settings_ui.aprs_freq_input.clear();
    app.settings_ui.editing = false;
}""",
        """#[inline(never)]
fn finish_edit(app: &mut App, save: bool) {
    if save { app.save_settings(); }
    app.settings_ui.editing = false;
}

fn commit_aprs_freq_input(app: &mut App, syst: &mut SYST) {
    let ok = !app.settings_ui.aprs_freq_input.is_empty();
    if ok {
        let hz = app.settings_ui.aprs_freq_input.value() * 1000;
        let clamped = hz.clamp(100_000_000, 999_999_999);
        settings_ops::apply(app, syst, settings::SettingItem::AprsFreq, clamped as i32);
    }
    app.settings_ui.aprs_freq_input.clear();
    finish_edit(app, ok);
}""",
        "commit_aprs_freq_finish_edit",
    )

    edit(
        "app/keys.rs",
        """fn dispatch_aprs_coord_input(app: &mut App, syst: &mut SYST, ev: KeyEvent, is_lat: bool) {""",
        """#[inline(never)]
fn dispatch_aprs_coord_input(app: &mut App, syst: &mut SYST, ev: KeyEvent, is_lat: bool) {""",
        "noinline_aprs_coord",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::TxPr => {
            let _ = w.write_str(match power_from_raw(current_value(app, item) as u8) {
                    Power::High => "HIGH",
                    Power::Low => "LOW",
                    #[cfg(k6_el_power)]
                    Power::ExtraLow => "EL",
                    Power::Mid => "MID",
                });
        }""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::TxPr => write_power(w, power_from_raw(current_value(app, item) as u8)),""",
        "settings_txpr_write_power",
    )

    edit(
        "app/keys.rs",
        """#[inline(never)]
fn finish_edit(app: &mut App, save: bool) {""",
        """#[inline(never)]
fn copy_cstr_prefix(dst: &mut [u8], src: &[u8]) {
    let n = dst.len();
    let len = src.iter().position(|&b| b == 0).unwrap_or(n).min(n);
    dst[..len].copy_from_slice(&src[..len]);
}

#[inline(never)]
fn finish_edit(app: &mut App, save: bool) {""",
        "copy_cstr_prefix_fn",
    )

    edit(
        "app/keys.rs",
        """                    } else if item == settings::SettingItem::AprsCall {
                        let mut init = [0u8; 6];
                        let src = &app.settings.aprs_callsign;
                        let len = src.iter().position(|&b| b == 0).unwrap_or(6).min(6);
                        init[..len].copy_from_slice(&src[..len]);
                        app.settings_ui.aprs_call_edit.start(init);
                    } else if item == settings::SettingItem::AprsDevName {
                        let mut init = [0u8; 6];
                        let src = &app.settings.aprs_dev_name;
                        let len = src.iter().position(|&b| b == 0).unwrap_or(6).min(6);
                        init[..len].copy_from_slice(&src[..len]);
                        app.settings_ui.aprs_dev_name_edit.start(init);
                    } else if item == settings::SettingItem::AprsComment {
                        let mut init = [0u8; 16];
                        let src = &app.settings.aprs_custom_comment;
                        let len = src.iter().position(|&b| b == 0).unwrap_or(16).min(16);
                        init[..len].copy_from_slice(&src[..len]);
                        app.settings_ui.aprs_comment_edit.start(init);""",
        """                    } else if item == settings::SettingItem::AprsCall {
                        let mut init = [0u8; 6];
                        copy_cstr_prefix(&mut init, &app.settings.aprs_callsign);
                        app.settings_ui.aprs_call_edit.start(init);
                    } else if item == settings::SettingItem::AprsDevName {
                        let mut init = [0u8; 6];
                        copy_cstr_prefix(&mut init, &app.settings.aprs_dev_name);
                        app.settings_ui.aprs_dev_name_edit.start(init);
                    } else if item == settings::SettingItem::AprsComment {
                        let mut init = [0u8; 16];
                        copy_cstr_prefix(&mut init, &app.settings.aprs_custom_comment);
                        app.settings_ui.aprs_comment_edit.start(init);""",
        "dispatch_settings_aprs_copy_cstr_prefix",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AprsDevInfo | SettingItem::AprsBatVolt => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }""",
        """        SettingItem::AprsDevInfo | SettingItem::AprsBatVolt => write_on_off(w, current_value(app, item) != 0),""",
        "settings_aprs_dev_write_on_off",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::Sftd => {
            let s = &mut app.sides[app.master];
            match s.vfo_chan {
                ChVfoMode::Vfo => s.freq_dir = v as u8,
                ChVfoMode::Channel => {
                    let (_, offset) = s.shift_dir_offset();
                    s.tx_freq_hz = match v {
                        1 => s.rx_freq_hz.saturating_add(offset),
                        2 => s.rx_freq_hz.saturating_sub(offset),
                        _ => s.rx_freq_hz,
                    };
                }
            }
            app.commit_side_change(syst);
        }
        SettingItem::Offse => {
            let s = &mut app.sides[app.master];
            match s.vfo_chan {
                ChVfoMode::Vfo => s.offset_hz = v as u32,
                ChVfoMode::Channel => {
                    let (dir, _) = s.shift_dir_offset();
                    s.tx_freq_hz = match dir {
                        1 => s.rx_freq_hz.saturating_add(v as u32),
                        2 => s.rx_freq_hz.saturating_sub(v as u32),
                        _ => s.rx_freq_hz,
                    };
                }
            }
            app.commit_side_change(syst);
        }""",
        """        SettingItem::Sftd => {
            let s = &mut app.sides[app.master];
            match s.vfo_chan {
                ChVfoMode::Vfo => s.freq_dir = v as u8,
                ChVfoMode::Channel => {
                    let (_, offset) = s.shift_dir_offset();
                    set_ch_tx_dir(s, v, offset);
                }
            }
            app.commit_side_change(syst);
        }
        SettingItem::Offse => {
            let s = &mut app.sides[app.master];
            match s.vfo_chan {
                ChVfoMode::Vfo => s.offset_hz = v as u32,
                ChVfoMode::Channel => {
                    let (dir, _) = s.shift_dir_offset();
                    set_ch_tx_dir(s, dir as i32, v as u32);
                }
            }
            app.commit_side_change(syst);
        }""",
        "settings_apply_sftd_offse_arms",
    )

    edit(
        "app/settings_ops.rs",
        """pub(super) fn apply(app: &mut App, syst: &mut SYST, item: SettingItem, v: i32) {""",
        """#[inline(never)]
fn set_ch_tx_dir(s: &mut super::side::Side, dir: i32, off: u32) {
    s.tx_freq_hz = match dir {
        1 => s.rx_freq_hz.saturating_add(off),
        2 => s.rx_freq_hz.saturating_sub(off),
        _ => s.rx_freq_hz,
    };
}

pub(super) fn apply(app: &mut App, syst: &mut SYST, item: SettingItem, v: i32) {""",
        "settings_set_ch_tx_dir_fn",
    )

    edit(
        "app/settings_ops.rs",
        """    let new_val = match item {
        SettingItem::Sql => clamp_step(cur, up, 0, 9),
        SettingItem::Step => clamp_step(cur, up, 0, STEP_LIST_DECI_HZ.len() as i32 - 1),
        SettingItem::Tot => clamp_step(cur, up, 0, 12),
        SettingItem::Sftd => clamp_step(cur, up, 0, 2),
        SettingItem::Tdr""",
        """    let new_val = match item {
        SettingItem::Tdr""",
        "settings_adjust_clamp_head",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::VoxDly => clamp_step(cur, up, 0, 15),
        SettingItem::Rptrl => clamp_step(cur, up, 0, 10),
        SettingItem::BootMode => clamp_step(cur, up, 0, 3),
        SettingItem::TxPr => clamp_step(cur, up, 0, if cfg!(k6_el_power) {3} else {2}),
        SettingItem::Roge => clamp_step(cur, up, 0, 1),
        SettingItem::RxCts | SettingItem::TxCts => wrap_step(cur, up, -1, SUBAUDIO_MAX_INDEX),
        SettingItem::AutoLk => clamp_step(cur, up, 0, 3),
        SettingItem::Vox => 1 - cur,
        SettingItem::VoxLv => clamp_step(cur, up, 1, 9),
        SettingItem::Rtone => clamp_step(cur, up, 0, 3),
        SettingItem::Contrast => clamp_step(cur, up, 0, 4),""",
        """        SettingItem::VoxLv => clamp_step(cur, up, 1, 9),
        SettingItem::RxCts | SettingItem::TxCts => wrap_step(cur, up, -1, SUBAUDIO_MAX_INDEX),
        SettingItem::AutoLk => clamp_step(cur, up, 0, 3),""",
        "settings_adjust_clamp_mid",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::ScanMd => clamp_step(cur, up, 0, 2),
        SettingItem::Rit => clamp_step(cur, up, -127, 127),
        SettingItem::Save => clamp_step(cur, up, 0, 4),
        SettingItem::Abr => clamp_step(cur, up, 0, 4),
        SettingItem::ChDisp => clamp_step(cur, up, 0, 2),
        SettingItem::Side1Short""",
        """        SettingItem::Rit => clamp_step(cur, up, -127, 127),
        SettingItem::Side1Short""",
        "settings_adjust_clamp_scan",
    )

    edit(
        "app/settings_ops.rs",
        """        SettingItem::AprsPath => clamp_step(cur, up, 0, 3),
        SettingItem::AprsSsid => clamp_step(cur, up, 0, 15),
        SettingItem::AprsSymbol => clamp_step(cur, up, 0, 10),
        SettingItem::AprsPower => clamp_step(cur, up, 0, 2),
        SettingItem::FLock => clamp_step(cur, up, 0, 9),""",
        """        SettingItem::Sql | SettingItem::FLock => clamp_step(cur, up, 0, 9),
        SettingItem::Step => clamp_step(cur, up, 0, STEP_LIST_DECI_HZ.len() as i32 - 1),
        SettingItem::Tot => clamp_step(cur, up, 0, 12),
        SettingItem::Sftd | SettingItem::ScanMd | SettingItem::ChDisp | SettingItem::AprsPower => clamp_step(cur, up, 0, 2),
        SettingItem::VoxDly | SettingItem::AprsSsid => clamp_step(cur, up, 0, 15),
        SettingItem::Rptrl | SettingItem::AprsSymbol => clamp_step(cur, up, 0, 10),
        SettingItem::BootMode | SettingItem::Rtone | SettingItem::AprsPath => clamp_step(cur, up, 0, 3),
        SettingItem::TxPr => clamp_step(cur, up, 0, if cfg!(k6_el_power) {3} else {2}),
        SettingItem::Roge => clamp_step(cur, up, 0, 1),
        SettingItem::Contrast | SettingItem::Save | SettingItem::Abr => clamp_step(cur, up, 0, 4),""",
        "settings_adjust_clamp_grouped",
    )

    edit(
        "app/keys.rs",
        """                    } else if item == settings::SettingItem::AprsLat {
                        app.settings_ui.aprs_lat_input.clear();
                        let v = app.settings.aprs_lat;
                        app.settings_ui.aprs_lat_neg = v != i32::MAX && v < 0;
                    } else if item == settings::SettingItem::AprsLon {
                        app.settings_ui.aprs_lon_input.clear();
                        let v = app.settings.aprs_lon;
                        app.settings_ui.aprs_lon_neg = v != i32::MAX && v < 0;""",
        """                    } else if item == settings::SettingItem::AprsLat || item == settings::SettingItem::AprsLon {
                        let (v, neg) = if item == settings::SettingItem::AprsLat {
                            app.settings_ui.aprs_lat_input.clear();
                            (app.settings.aprs_lat, &mut app.settings_ui.aprs_lat_neg)
                        } else {
                            app.settings_ui.aprs_lon_input.clear();
                            (app.settings.aprs_lon, &mut app.settings_ui.aprs_lon_neg)
                        };
                        *neg = v != i32::MAX && v < 0;""",
        "dispatch_settings_aprs_coord_init",
    )

    edit(
        "app/keys.rs",
        """    let side = &mut app.sides[app.master];
    side.vfo_backup = super::side::VfoBackup {
        rx_freq_hz: side.rx_freq_hz,
        freq_dir: side.freq_dir,
        offset_hz: side.offset_hz,
        wide_band: side.cfg.wide_band,
        power: side.cfg.power,
        subaudio_tx: side.cfg.subaudio_tx,
        subaudio_rx: side.cfg.subaudio_rx,
        ani_target: side.ani_target,
    };
    // Preserve the VFO snapshot as the return target for the ordinary short V/M toggle.
    app.save_vfo();
    let channel = app.storage.read_channel(slot);
    app.sides[app.master].load_channel(slot, &channel);
    app.save_channel_state();
    app.sync_watching_to_master(syst);
}""",
        """    let side = &mut app.sides[app.master];
    let (rx, dir, off) = (side.rx_freq_hz, side.freq_dir, side.offset_hz);
    snapshot_vfo_backup(side, rx, dir, off);
    // Preserve the VFO snapshot as the return target for the ordinary short V/M toggle.
    app.save_vfo();
    let channel = app.storage.read_channel(slot);
    app.sides[app.master].load_channel(slot, &channel);
    app.save_channel_state();
    app.sync_watching_to_master(syst);
}

#[inline(never)]
fn snapshot_vfo_backup(side: &mut super::side::Side, rx_freq_hz: u32, freq_dir: u8, offset_hz: u32) {
    side.vfo_backup = super::side::VfoBackup {
        rx_freq_hz,
        freq_dir,
        offset_hz,
        wide_band: side.cfg.wide_band,
        power: side.cfg.power,
        subaudio_tx: side.cfg.subaudio_tx,
        subaudio_rx: side.cfg.subaudio_rx,
        ani_target: side.ani_target,
    };
}""",
        "keys_save_vfo_backup_fn",
    )

    edit(
        "app/keys.rs",
        """    side.vfo_backup = super::side::VfoBackup {
        rx_freq_hz: rx,
        freq_dir,
        offset_hz,
        wide_band: side.cfg.wide_band,
        power: side.cfg.power,
        subaudio_tx: side.cfg.subaudio_tx,
        subaudio_rx: side.cfg.subaudio_rx,
        ani_target: side.ani_target,
    };""",
        """    snapshot_vfo_backup(side, rx, freq_dir, offset_hz);""",
        "keys_recall_vfo_backup_call",
    )

    edit(
        "app/name_edit.rs",
        """    pub fn start(&mut self, initial: [u8; N]) {""",
        """    #[inline(never)]
    pub fn start(&mut self, initial: [u8; N]) {""",
        "noinline_name_edit_start",
    )

    edit(
        "app/settings_ops.rs",
        """#[inline(never)]
pub(crate) fn signed_field""",
        """fn static_value_str(app: &App, item: SettingItem) -> Option<&'static str> {
    let v = current_value(app, item);
    Some(match item {
        SettingItem::BootMode => match v { 1 => "VOLT", 2 => "MSG", 3 => "LOGO", _ => "NONE" },
        SettingItem::Roge => if v == 1 { "ROGER" } else { "OFF" },
        SettingItem::AutoLk | SettingItem::Abr => match v { 1 => "5S", 2 => "10S", 3 => "15S", 4 => "20S", _ => "OFF" },
        SettingItem::Wn => if v != 0 { "NARROW" } else { "WIDE" },
        SettingItem::ScanMd => match v { 0 => "TIME", 2 => "STOP", _ => "CARR" },
        SettingItem::ChDisp => match v { 1 => "NAME", 2 => "NAME+F", _ => "FREQ" },
        SettingItem::FLock => BandLock::from_u8(v.clamp(0, 9) as u8).label(),
        SettingItem::BkIn => match v { 1 => "SEMI", 2 => "FULL", _ => "OFF" },
        SettingItem::AprsPath => match v { 1 => "WIDE2-2", 2 => "ARISS", 3 => "DIRECT", _ => "W1-1,W2-1" },
        SettingItem::AprsSymbol => super::aprs_ops::symbol_preset(v as u8).2,
        SettingItem::AprsPower => match v { 1 => "MID", 2 => "HIGH", _ => "LOW" },
        _ => return None,
    })
}

#[inline(never)]
pub(crate) fn signed_field""",
        "settings_static_value_str_fn",
    )

    edit(
        "app/settings_ops.rs",
        """pub fn value_text_for(app: &mut App, index: usize, item: SettingItem, w: &mut dyn Write) {
    if item.is_placeholder() {
        let _ = w.write_str("----");
        return;
    }""",
        """pub fn value_text_for(app: &mut App, index: usize, item: SettingItem, w: &mut dyn Write) {
    if item.is_placeholder() {
        let _ = w.write_str("----");
        return;
    }
    if let Some(s) = static_value_str(app, item) {
        let _ = w.write_str(s);
        return;
    }""",
        "settings_static_value_str_call",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Step => {
            let deci_hz = STEP_LIST_DECI_HZ[current_value(app, item) as usize];
            let _ = { decimal_pair(w,(deci_hz/100) as u32,(deci_hz%100) as u32,2); w.write_str("k") };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Tdr
        | SettingItem::BusyLock
        | SettingItem::TxForbid
        | SettingItem::Beep
        | SettingItem::ActionBeep
        | SettingItem::Tail
        | SettingItem::BootSnd
        | SettingItem::AprsDevInfo
        | SettingItem::AprsBatVolt
        | SettingItem::Vox => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::BootMode => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "VOLT",
                    2 => "MSG",
                    3 => "LOGO",
                    _ => "NONE",
                });
        }
        SettingItem::BattCal => {""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Step => {
            let deci_hz = STEP_LIST_DECI_HZ[current_value(app, item) as usize];
            let _ = { decimal_pair(w,(deci_hz/100) as u32,(deci_hz%100) as u32,2); w.write_str("k") };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Tdr
        | SettingItem::BusyLock
        | SettingItem::TxForbid
        | SettingItem::Beep
        | SettingItem::ActionBeep
        | SettingItem::Tail
        | SettingItem::BootSnd
        | SettingItem::AprsDevInfo
        | SettingItem::AprsBatVolt
        | SettingItem::Vox => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }
        SettingItem::BattCal => {""",
        "settings_rm_str_arms_1",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Rptrl => {
            let v = current_value(app, item);
            let _ = if v == 0 {
                w.write_str("OFF")
            } else {
                { signed_field(w,v*100,false); w.write_str("MS") }
            };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Roge => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "ROGER",
                    _ => "OFF",
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::AutoLk | SettingItem::Abr => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "5S",
                    2 => "10S",
                    3 => "15S",
                    4 => "20S",
                    _ => "OFF",
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Vox => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "ON"
                } else {
                    "OFF"
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Rtone => {
            let idx = current_value(app, item).clamp(0, 3) as usize;
            let _ = { crate::ui::decimal_field(w,RTONE_HZ_DIV_10[idx] as u32*10,1,b'0'); w.write_str("Hz") };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Wn => {
            let _ = w.write_str(if current_value(app, item) != 0 {
                    "NARROW"
                } else {
                    "WIDE"
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::TxPr => write_power(w, power_from_raw(current_value(app, item) as u8)),
        SettingItem::RxCts | SettingItem::TxCts => {""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::Rptrl => {
            let v = current_value(app, item);
            let _ = if v == 0 {
                w.write_str("OFF")
            } else {
                { signed_field(w,v*100,false); w.write_str("MS") }
            };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Rtone => {
            let idx = current_value(app, item).clamp(0, 3) as usize;
            let _ = { crate::ui::decimal_field(w,RTONE_HZ_DIV_10[idx] as u32*10,1,b'0'); w.write_str("Hz") };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::TxPr => write_power(w, power_from_raw(current_value(app, item) as u8)),
        SettingItem::RxCts | SettingItem::TxCts => {""",
        "settings_rm_str_arms_23",
    )

    edit(
        "app/settings_ops.rs",
        """            }
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::ScanMd => {
            let _ = w.write_str(match current_value(app, item) {
                    0 => "TIME",
                    2 => "STOP",
                    _ => "CARR",
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Rit => {
            let hz = current_value(app, item) * RIT_STEP_HZ;
            signed_field(w, hz, hz != 0);
            let _ = w.write_str("Hz");
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Save => {
            let v = current_value(app, item);
            let _ = if v == 0 {
                w.write_str("OFF")
            } else {
                { signed_field(w,v,false); Ok::<(),core::fmt::Error>(()) }
            };
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Abr => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "5S",
                    2 => "10S",
                    3 => "15S",
                    4 => "20S",
                    _ => "OFF",
                });
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::ChDisp => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "NAME",
                    2 => "NAME+F",
                    _ => "FREQ",
                });
        }
        SettingItem::Side1Short""",
        """            }
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Rit => {
            let hz = current_value(app, item) * RIT_STEP_HZ;
            signed_field(w, hz, hz != 0);
            let _ = w.write_str("Hz");
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::Save => {
            let v = current_value(app, item);
            let _ = if v == 0 {
                w.write_str("OFF")
            } else {
                { signed_field(w,v,false); Ok::<(),core::fmt::Error>(()) }
            };
        }
        SettingItem::Side1Short""",
        "settings_rm_str_arms_45",
    )

    edit(
        "app/settings_ops.rs",
        """                let _ = w.write_str(keyfn::from_u8(idx).label());
        }
        SettingItem::FLock => {
            let idx = current_value(app, item).clamp(0, 9) as u8;
            let _ = w.write_str(BandLock::from_u8(idx).label());
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::BkIn => {
            let _ = w.write_str(match current_value(app, item) {
                    1 => "SEMI",
                    2 => "FULL",
                    _ => "OFF",
                });
        }
        SettingItem::AprsCall =>""",
        """                let _ = w.write_str(keyfn::from_u8(idx).label());
        }
        SettingItem::AprsCall =>""",
        "settings_rm_str_arms_6",
    )

    edit(
        "app/settings_ops.rs",
        """                let _ = w.write_str("'");
            }
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::AprsPath => {
            let idx = current_value(app, item) as usize;
            let s = match idx {
                1 => "WIDE2-2",
                2 => "ARISS",
                3 => "DIRECT",
                _ => "W1-1,W2-1",
            };
            let _ = w.write_str(s);
        }
        SettingItem::AprsDevInfo | SettingItem::AprsBatVolt => write_on_off(w, current_value(app, item) != 0),
        SettingItem::AprsDevName =>""",
        """                let _ = w.write_str("'");
            }
        }
        SettingItem::AprsDevInfo | SettingItem::AprsBatVolt => write_on_off(w, current_value(app, item) != 0),
        SettingItem::AprsDevName =>""",
        "settings_rm_str_arms_7",
    )

    edit(
        "app/settings_ops.rs",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::AprsSsid => {
            let _ = { let _=w.write_str("-"); signed_field(w,current_value(app,item),false); Ok::<(),core::fmt::Error>(()) };
        }
        SettingItem::AprsSymbol => {
            let idx = current_value(app, item) as usize;
            let label = super::aprs_ops::symbol_preset(idx as u8).2;
            let _ = w.write_str(label);
        }
        #[cfg(not(k6_settings_page))]
        SettingItem::AprsPower => {
            let label = match current_value(app, item) {
                1 => "MID",
                2 => "HIGH",
                _ => "LOW",
            };
            let _ = w.write_str(label);
        }
        _ => {""",
        """        #[cfg(not(k6_settings_page))]
        SettingItem::AprsSsid => {
            let _ = { let _=w.write_str("-"); signed_field(w,current_value(app,item),false); Ok::<(),core::fmt::Error>(()) };
        }
        _ => {""",
        "settings_rm_str_arms_8",
    )

    edit(
        "ui/mod.rs",
        """impl<const N: usize> core::fmt::Write for TextBuf<N> {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        crate::out::Sink::bytes(self, s.as_bytes());
        Ok(())
    }
}""",
        """#[inline(never)]
fn textbuf_char(buf: &mut [u8], len: &mut usize, c: char) {
    if c.is_ascii() {
        let b = c as u8;
        textbuf_bytes(buf, len, core::slice::from_ref(&b));
    }
}

impl<const N: usize> core::fmt::Write for TextBuf<N> {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        textbuf_bytes(&mut self.buf, &mut self.len, s.as_bytes());
        Ok(())
    }
    fn write_char(&mut self, c: char) -> core::fmt::Result {
        textbuf_char(&mut self.buf, &mut self.len, c);
        Ok(())
    }
    #[cfg(feature = "blowfang-host")]
    fn write_fmt(&mut self, _: core::fmt::Arguments<'_>) -> core::fmt::Result {
        Ok(())
    }
}""",
        "textbuf_fmt_write_slim",
    )

    edit(
        "device/display.rs",
        """    #[cfg(not(banded))]
    pub fn flush(&mut self) {
        if let Some(ref mut lcd) = self.lcd {
            lcd.flush().ok();
        }
    }""",
        """    #[cfg(not(banded))]
    #[inline(never)]
    pub fn flush(&mut self) {
        if let Some(ref mut lcd) = self.lcd {
            lcd.flush().ok();
        }
    }""",
        "display_flush_noinline",
    )

    edit(
        "ui/fm.rs",
        """    let mut header: TextBuf<20> = TextBuf::new();
    if app.fm_is_channel_mode() {
        ui_buf_out!(header, "FM CH {:02}", app.fm_channel_index() + 1).ok();
    } else {
        ui_buf_out!(header, "FM VFO").ok();
    }
    Text::new(header.as_str(), Point::new(4, 12), small)""",
        """    let mut header: TextBuf<20> = TextBuf::new();
    let h_str = if app.fm_is_channel_mode() {
        header.write_str("FM CH ").ok();
        super::decimal_field(&mut header, (app.fm_channel_index() + 1) as u32, 2, b'0');
        header.as_str()
    } else {
        "FM VFO"
    };
    Text::new(h_str, Point::new(4, 12), small)""",
        "ui_fm_header_no_out",
    )

    edit(
        "ui/fm.rs",
        """    let mut status: TextBuf<20> = TextBuf::new();
    if app.fm_is_seeking() {
        ui_buf_out!(status, "SEEK...").ok();
    } else {
        ui_buf_out!(status, "RSSI {}", app.fm_rssi()).ok();
    }
    Text::new(status.as_str(), Point::new(4, 52), small)
        .draw(lcd)
        .ok();

    Text::new("VM CH/VFO  MENU SAVE", Point::new(2, 62), small)
        .draw(lcd)
        .ok();
}

fn draw_freq_input<D>(lcd: &mut D, app: &app::App, baseline_y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.fm_input_len();
    let mut buf: TextBuf<8> = TextBuf::new();
    if app.fm_is_channel_mode() {
        for pos in 0..2usize {
            if pos < len {
                ui_buf_out!(buf, "{}", app.fm_input_digit(pos)).ok();
            } else {
                ui_buf_out!(buf, "-").ok();
            }
        }
    } else {
        for pos in 0..4usize {
            if pos == 3 {
                ui_buf_out!(buf, ".").ok();
            }
            if pos < len {
                ui_buf_out!(buf, "{}", app.fm_input_digit(pos)).ok();
            } else {
                ui_buf_out!(buf, "-").ok();
            }
        }
    }
    draw_right_aligned(lcd, buf.as_str(), &PROFONT_14_POINT, baseline_y);
}""",
        """    let mut status: TextBuf<20> = TextBuf::new();
    let s_str = if app.fm_is_seeking() {
        "SEEK..."
    } else {
        status.write_str("RSSI ").ok();
        super::decimal_field(&mut status, app.fm_rssi() as u32, 1, b'0');
        status.as_str()
    };
    Text::new(s_str, Point::new(4, 52), small)
        .draw(lcd)
        .ok();

    Text::new("VM CH/VFO  MENU SAVE", Point::new(2, 62), small)
        .draw(lcd)
        .ok();
}

fn draw_freq_input<D>(lcd: &mut D, app: &app::App, baseline_y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.fm_input_len();
    let mut buf: TextBuf<16> = TextBuf::new();
    let count = if app.fm_is_channel_mode() { 2 } else { 4 };
    for pos in 0..count {
        if pos == 3 {
            buf.write_char('.').ok();
        }
        let ch = if pos < len { (b'0' + app.fm_input_digit(pos)) as char } else { '-' };
        buf.write_char(ch).ok();
    }
    draw_right_aligned(lcd, buf.as_str(), &PROFONT_14_POINT, baseline_y);
}""",
        "ui_fm_status_input_no_out",
    )

    edit(
        "ui/standby.rs",
        """    let mut big: TextBuf<8> = TextBuf::new();
    super::frequency_field(&mut big,mhz,khz,3);
    let mut small: TextBuf<4> = TextBuf::new();""",
        """    let mut big: TextBuf<16> = TextBuf::new();
    super::frequency_field(&mut big,mhz,khz,3);
    let mut small: TextBuf<16> = TextBuf::new();""",
        "standby_freq_textbuf_unify",
    )

    edit(
        "ui/standby.rs",
        """        let secs = app.tx_elapsed_seconds();
        let mut buf: TextBuf<8> = TextBuf::new();""",
        """        let secs = app.tx_elapsed_seconds();
        let mut buf: TextBuf<16> = TextBuf::new();""",
        "standby_tx_elapsed_textbuf16",
    )

    edit(
        "ui/standby.rs",
        """        } else {
            let mut chan_label: TextBuf<8> = TextBuf::new();""",
        """        } else {
            let mut chan_label: TextBuf<16> = TextBuf::new();""",
        "standby_chan_label_textbuf16",
    )

    edit(
        "ui/standby.rs",
        """                let frac = (freq_hz % 1_000_000) / 10;
                let mut freq_line: TextBuf<12> = TextBuf::new();""",
        """                let frac = (freq_hz % 1_000_000) / 10;
                let mut freq_line: TextBuf<16> = TextBuf::new();""",
        "standby_freq_line_textbuf16",
    )

    edit(
        "ui/standby.rs",
        """fn draw_freq_input<D>(lcd: &mut D, app: &app::App, baseline_y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.freq_input_len();
    let mut buf: TextBuf<8> = TextBuf::new();""",
        """fn draw_freq_input<D>(lcd: &mut D, app: &app::App, baseline_y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.freq_input_len();
    let mut buf: TextBuf<16> = TextBuf::new();""",
        "standby_freq_input_textbuf16",
    )

    edit(
        "ui/standby.rs",
        """fn draw_channel_number_input<D>(lcd: &mut D, app: &app::App, y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.channel_input_len();
    let mut buf: TextBuf<8> = TextBuf::new();""",
        """fn draw_channel_number_input<D>(lcd: &mut D, app: &app::App, y: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    let len = app.channel_input_len();
    let mut buf: TextBuf<16> = TextBuf::new();""",
        "standby_chan_input_textbuf16",
    )

    edit(
        "ui/standby.rs",
        """    let cap = app.dtmf_dial_capacity();
    let mut buf: TextBuf<17> = TextBuf::new();""",
        """    let cap = app.dtmf_dial_capacity();
    let mut buf: TextBuf<20> = TextBuf::new();""",
        "standby_dtmf_textbuf20",
    )

    edit(
        "ui/standby.rs",
        """    let mut line: TextBuf<12> = TextBuf::new();
    line.write_str("ANI ").ok();""",
        """    let mut line: TextBuf<16> = TextBuf::new();
    line.write_str("ANI ").ok();""",
        "standby_ani_textbuf16",
    )

if __name__ == "__main__":
    main()
