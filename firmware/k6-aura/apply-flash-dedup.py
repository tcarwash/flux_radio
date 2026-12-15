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
            """                    SettingItem::AprsLat => {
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
                    }""",
            """                    SettingItem::AprsLat => {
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
                    }""",
        ],
        """                    SettingItem::AprsLat => {
                        app.settings_ui.aprs_lat_input.write_display(2, w);
                        let _ = w.write_str(if app.settings_ui.aprs_lat_neg { "S" } else { "N" });
                    }
                    _ /* AprsLon */ => {
                        app.settings_ui.aprs_lon_input.write_display(3, w);
                        let _ = w.write_str(if app.settings_ui.aprs_lon_neg { "W" } else { "E" });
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


if __name__ == "__main__":
    main()
