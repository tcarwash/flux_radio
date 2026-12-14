#!/usr/bin/env python3
"""Wire on-radio Memory Categories (K6CG v1, KUL2 object 241) into CHANNELS UI.

BAND or # in the CHANNELS list cycles through categories (ALL -> 1..ng -> ALL),
filtering channels by verified 32-byte record CRC32 fingerprints.
Falls back cleanly to ALL when KU_OBJECT_MEM_GROUPS (241) is absent or corrupt.
"""
from pathlib import Path
import sys

CHANLIST_OLD = """struct ChanList {
    occupied: [u8; OCCUPIED_BYTES],
    selected: Option<u16>,
}

impl ChanList {
    const fn blank() -> Self {
        ChanList {
            occupied: [0; OCCUPIED_BYTES],
            selected: None,
        }
    }

    fn scan(app: &mut App) -> Self {
        let mut occupied = [0u8; OCCUPIED_BYTES];
        for n in 0..=MAX_CHANNEL_NUM {
            if !app.storage_mut().is_channel_empty(n) {
                occupied[n as usize / 8] |= 1 << (n % 8);
            }
        }
        let selected = Self::find_slot(&occupied,0,1,0,true);
        ChanList { occupied, selected }
    }"""

CHANLIST_NEW = """struct ChanList {
    occupied: [u8; OCCUPIED_BYTES],
    selected: Option<u16>,
    group_filter: u8,
    group_count: u8,
    group_name: [u8; 12],
    group_name_len: u8,
}

impl ChanList {
    const fn blank() -> Self {
        ChanList {
            occupied: [0; OCCUPIED_BYTES],
            selected: None,
            group_filter: 0,
            group_count: 0,
            group_name: [0; 12],
            group_name_len: 0,
        }
    }

    fn scan(app: &mut App) -> Self {
        Self::scan_group(app, 0)
    }

    fn scan_group(app: &mut App, mut group_filter: u8) -> Self {
        let mut occupied = [0u8; OCCUPIED_BYTES];
        let mut group_count: u8 = 0;
        let mut group_name = [0u8; 12];
        let mut group_name_len: u8 = 0;
        #[cfg(k6_user_store)]
        let mut blob_buf = [0u8; 1024];
        #[cfg(k6_user_store)]
        let mut blob_len: usize = 0;

        #[cfg(k6_user_store)]
        {
            unsafe extern "C" {
                fn k6_mg_init_blob(blob: *const u8, len: u32) -> i32;
                fn k6_mg_group_name(
                    blob: *const u8,
                    len: u32,
                    group_id: u32,
                    out: *mut u8,
                    out_cap: u32,
                ) -> i32;
            }
            if let Some((addr, len)) =
                crate::app::pager::library_location(&mut app.storage.norflash, 241)
            {
                let n = len as usize;
                if n > 0 && n <= blob_buf.len() {
                    app.storage.norflash.read_bytes(addr, &mut blob_buf[..n]);
                    let ng = unsafe { k6_mg_init_blob(blob_buf.as_ptr(), n as u32) };
                    if ng > 0 {
                        blob_len = n;
                        group_count = ng as u8;
                        if group_filter > group_count {
                            group_filter = 0;
                        }
                        if group_filter > 0 {
                            let mut tmp = [0u8; 13];
                            let r = unsafe {
                                k6_mg_group_name(
                                    blob_buf.as_ptr(),
                                    n as u32,
                                    group_filter as u32,
                                    tmp.as_mut_ptr(),
                                    tmp.len() as u32,
                                )
                            };
                            if r > 0 {
                                let clen = (r as usize).min(group_name.len());
                                group_name[..clen].copy_from_slice(&tmp[..clen]);
                                group_name_len = clen as u8;
                            } else {
                                group_filter = 0;
                            }
                        }
                    } else {
                        group_filter = 0;
                    }
                } else {
                    group_filter = 0;
                }
            } else {
                group_filter = 0;
            }
        }
        #[cfg(not(k6_user_store))]
        {
            group_filter = 0;
        }

        for n in 0..=MAX_CHANNEL_NUM {
            #[cfg(k6_user_store)]
            if group_filter > 0 && blob_len > 0 {
                unsafe extern "C" {
                    fn k6_mg_slot_matches(
                        blob: *const u8,
                        len: u32,
                        group_id: u32,
                        slot: u16,
                        raw32: *const u8,
                    ) -> u32;
                }
                let raw = app.storage_mut().read_channel(n).to_bytes();
                let empty = raw.iter().all(|&b| b == 0xFF);
                if !empty
                    && unsafe {
                        k6_mg_slot_matches(
                            blob_buf.as_ptr(),
                            blob_len as u32,
                            group_filter as u32,
                            n,
                            raw.as_ptr(),
                        )
                    } != 0
                {
                    occupied[n as usize / 8] |= 1 << (n % 8);
                }
                continue;
            }
            if !app.storage_mut().is_channel_empty(n) {
                occupied[n as usize / 8] |= 1 << (n % 8);
            }
        }
        let selected = Self::find_slot(&occupied, 0, 1, 0, true);
        ChanList {
            occupied,
            selected,
            group_filter,
            group_count,
            group_name,
            group_name_len,
        }
    }"""

DISPATCH_OLD = """        KeyId::Exit if ev.kind == KeyEventKind::Single => {
            app.mode = Mode::Standby;"""

DISPATCH_NEW = """        KeyId::Band | KeyId::Pound if ev.kind == KeyEventKind::Single => {
            let next_group = if list.group_count == 0 {
                0
            } else if list.group_filter >= list.group_count {
                0
            } else {
                list.group_filter + 1
            };
            app.chanmgr.phase = Phase::List(ChanList::scan_group(app, next_group));
        }
        KeyId::Exit if ev.kind == KeyEventKind::Single => {
            app.mode = Mode::Standby;"""

TITLE_HELPER = """pub(super) fn list_title(app: &App, w: &mut dyn core::fmt::Write) {
    if let Phase::List(list) = &app.chanmgr.phase {
        if list.group_filter > 0 && list.group_name_len > 0 {
            if let Ok(name) = core::str::from_utf8(&list.group_name[..list.group_name_len as usize]) {
                let _ = write!(w, "CH:{}", name);
                return;
            }
        }
    }
    let _ = w.write_str("CHANNELS");
}

"""

MOD_TITLE_ANCHOR = """    pub fn chanmgr_list_row_count(&self) -> usize {"""
MOD_TITLE_NEW = """    pub fn chanmgr_list_title(&self, w: &mut dyn core::fmt::Write) {
        chanmgr::list_title(self, w);
    }
    pub fn chanmgr_list_row_count(&self) -> usize {"""

UI_OLD = """        let selected = app.chanmgr_list_selected_index();
        let mut source = ChanListSource(app);
        draw_list(lcd, "CHANNELS", &mut source, selected, false);"""

UI_NEW = """        let mut title: TextBuf<16> = TextBuf::new();
        app.chanmgr_list_title(&mut title);
        let selected = app.chanmgr_list_selected_index();
        let mut source = ChanListSource(app);
        draw_list(lcd, title.as_str(), &mut source, selected, false);"""


def apply(root: Path):
    if root.name != "aura-fd6818b-port" or root.parent.name != "build":
        raise ValueError("Refusing non-generated Aura checkout")

    app_ch = root / "src/app/chanmgr.rs"
    s = app_ch.read_text()
    if "chanmgr_list_title" not in s:
        if s.count(CHANLIST_OLD) != 1:
            raise ValueError("chanmgr.rs: ChanList anchor missing or duplicated")
        if s.count(DISPATCH_OLD) != 1:
            raise ValueError("chanmgr.rs: dispatch_list anchor missing or duplicated")
        s = s.replace(CHANLIST_OLD, CHANLIST_NEW, 1)
        s = s.replace(DISPATCH_OLD, DISPATCH_NEW, 1)
        anchor = "pub(super) fn list_row_count(app: &App) -> usize {"
        if s.count(anchor) != 1:
            raise ValueError("chanmgr.rs: list_row_count anchor missing")
        s = s.replace(anchor, TITLE_HELPER + anchor, 1)
        app_ch.write_text(s)

    app_mod = root / "src/app/mod.rs"
    ms = app_mod.read_text()
    if "chanmgr_list_title" not in ms:
        if ms.count(MOD_TITLE_ANCHOR) != 1:
            raise ValueError("app/mod.rs: chanmgr_list_row_count anchor missing")
        app_mod.write_text(ms.replace(MOD_TITLE_ANCHOR, MOD_TITLE_NEW, 1))

    ui_ch = root / "src/ui/chanmgr.rs"
    us = ui_ch.read_text()
    if "chanmgr_list_title" not in us:
        if us.count(UI_OLD) != 1:
            raise ValueError("ui/chanmgr.rs: draw_list anchor missing")
        ui_ch.write_text(us.replace(UI_OLD, UI_NEW, 1))
    print("Applied on-radio Memory Categories filter to CHANNELS UI")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-memory-categories.py GENERATED_AURA_DIR")
    apply(Path(sys.argv[1]))
