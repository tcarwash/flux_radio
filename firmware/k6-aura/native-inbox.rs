// Native, local-key-only Inbox. C-owned resident is the sole notice owner.
// EXPLORE-style inverted header, selected row and bounded detail card.
// Sender and mode are the validated notice's existing callsign/source fields;
// this does not classify reception or infer a sender from RF signal strength.
use crate::app;
use embedded_graphics::mono_font::{ascii::{FONT_4X6, FONT_6X10}, MonoTextStyle};
use embedded_graphics::pixelcolor::BinaryColor;
use embedded_graphics::prelude::*;
use embedded_graphics::primitives::Rectangle;
#[cfg(not(k6_font_subset))]
use embedded_graphics::text::Text;
#[cfg(k6_font_subset)]
use crate::ui::compact_text::Text;

#[repr(C)]
pub(crate) struct Notice {
    pub sequence: u32,
    created_ms: u32,
    ttl_ms: u32,
    nonce: u32,
    pub(crate) source: u16,
    pub(crate) kind: u8,
    action: u8,
    unread: u8,
    length: u8,
    pub(crate) callsign: [u8; 8],
    text: [u8; 24],
}

unsafe extern "C" {
    fn k6_inbox_status() -> i32;
    fn k6_inbox_copy(index: u32, out: *mut Notice) -> i32;
    fn k6_inbox_local_action(sequence: u32, requested: u32) -> i32;
    fn k6_inbox_notice_freq(index: u32) -> u32;
    fn k6_mode_label(mode_id: u16) -> *const u8;
}

#[inline(never)]
pub(crate) fn notice_freq(index: u8) -> u32 {
    unsafe { k6_inbox_notice_freq(u32::from(index)) }
}

#[inline(never)]
pub(crate) fn status() -> i32 { unsafe { k6_inbox_status() } }

#[inline(never)]
pub(crate) fn copy_notice(index: u8) -> Option<Notice> {
    let mut snapshot = core::mem::MaybeUninit::<Notice>::uninit();
    if unsafe { k6_inbox_copy(u32::from(index), snapshot.as_mut_ptr()) } != 0 {
        return None;
    }
    Some(unsafe { snapshot.assume_init() })
}

#[inline(never)]
pub(crate) fn reply_target(index: u8) -> Option<(u16, [u8; 8])> {
    let n = copy_notice(index)?;
    if (n.kind == 3 || n.kind == 4) && (0x0200..=0x0203).contains(&n.source) {
        Some((n.source, if n.kind == 4 { n.callsign } else { [0; 8] }))
    } else {
        None
    }
}

#[inline(never)]
pub(crate) fn local_action(index: u8, requested: u32) -> bool {
    if requested != 1 && requested != 4 { return false; }
    let Some(notice) = copy_notice(index) else { return false; };
    notice.sequence != 0 &&
        unsafe { k6_inbox_local_action(notice.sequence, requested) } == 0
}

// Reuse the compact native Text renderer and existing 4x6/6x10 fonts;
// no extra glyph walker, fonts, SPI reads or resident allocations.
#[inline(never)]
fn small<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, x: i32, y: i32, bytes: &[u8], on: bool) {
    let ink = if on { BinaryColor::On } else { BinaryColor::Off };
    let label = unsafe { core::str::from_utf8_unchecked(bytes) };
    Text::new(label, Point::new(x, y + FONT_4X6.baseline as i32),
              MonoTextStyle::new(&FONT_4X6, ink)).draw(lcd).ok();
}

fn heading<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, text: &str, x: i32, y: i32) {
    Text::new(text, Point::new(x, y), MonoTextStyle::new(&FONT_6X10, BinaryColor::Off))
        .draw(lcd).ok();
}

// Copy printable ASCII into the line without formatting/allocations.
// Resident C checks all message bytes and optional callsign before the copy.
#[inline(never)]
fn add(buf: &mut [u8; 32], offset: usize, bytes: &[u8]) -> usize {
    let len = bytes.len().min(buf.len().saturating_sub(offset));
    buf[offset..offset + len].copy_from_slice(&bytes[..len]);
    offset + len
}

fn cstr_or<'a>(b: &'a [u8], fallback: &'a [u8]) -> &'a [u8] {
    let len = b.iter().position(|&c| c == 0).unwrap_or(b.len());
    if len == 0 { fallback } else { &b[..len] }
}

fn caller(n: &Notice) -> &[u8] { cstr_or(&n.callsign, b"UNKNOWN") }

fn mode_name(id: u16, fallback: &mut [u8; 6]) -> &[u8] {
    let p = unsafe { k6_mode_label(id) };
    if !p.is_null() {
        unsafe {
            let mut n = 0usize;
            while n < 12 && *p.add(n) != 0 { n += 1; }
            return core::slice::from_raw_parts(p, n);
        }
    }
    let hex = b"0123456789ABCDEF";
    fallback[0] = b'0';
    fallback[1] = b'x';
    for i in 0..4 {
        fallback[2 + i] = hex[((id >> (12 - 4*i)) & 15) as usize];
    }
    fallback
}

#[inline(never)]
fn draw_item<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, index: u8, chosen: u8) {
    let y = 12 + 7 * i32::from(index);
    let selected = index == chosen;
    if selected {
        lcd.fill_solid(&Rectangle::new(Point::new(0, y), Size::new(128, 7)), BinaryColor::On).ok();
    }
    let mut line = [b' '; 32];
    let mut n = 0;
    let mut record = core::mem::MaybeUninit::<Notice>::uninit();
    if unsafe { k6_inbox_copy(u32::from(index), record.as_mut_ptr()) } != 0 {
        n = add(&mut line, n, b"? BAD ENTRY");
    } else {
        let notice = unsafe { record.assume_init() };
        line[0] = if notice.unread != 0 { b'*' } else { b' ' };
        n = match notice.kind {
            1 => add(&mut line, 1, b" SYS  "),
            2 => add(&mut line, 1, b" SYS! "),
            3 => add(&mut line, 1, b" MODEM"),
            4 => add(&mut line, 1, b" RADIO"),
            _ => add(&mut line, 1, b" OTHER"),
        };
        n = add(&mut line, n, b" ");
        if notice.kind == 4 {
            n = add(&mut line, n, caller(&notice));
            n = add(&mut line, n, b": ");
        }
        let preview = &notice.text[..usize::from(notice.length).min(24)];
        let preview = if notice.kind == 3 && preview.starts_with(b"MODEM ") {
            &preview[6..]
        } else { preview };
        n = add(&mut line, n, preview);
    }
    small(lcd, 0, y, &line[..n.min(32)], !selected);
}

// Trusted host nonce carries only a fixed, allowlisted reason in its high
// byte. Never derive SYSTEM/ERROR from module-controlled radio metadata.
fn system_facility_level(n: &Notice) -> &'static [u8] {
    if n.source != 0 || (n.kind != 1 && n.kind != 2) {
        return b"LOCAL SYSTEM";
    }
    match n.nonce >> 24 {
        1 => b"SERIAL WARN",
        2 => b"SERIAL INFO",
        3 => b"MODEM WARN",
        4 => b"MODEM ERROR",
        5 => b"STORE ERROR",
        6 => b"POWER WARN",
        7 => b"SYSTEM INFO",
        8 => b"STORE ERROR",
        _ => b"LOCAL SYSTEM",
    }
}

#[inline(never)]
fn draw_details<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, index: u8) {
    let mut record = core::mem::MaybeUninit::<Notice>::uninit();
    if unsafe { k6_inbox_copy(u32::from(index), record.as_mut_ptr()) } != 0 {
        small(lcd, 2, 44, b"NO ENTRY", true);
        return;
    }
    let n = unsafe { record.assume_init() };
    let mut field = [b' '; 32];
    let mut len = 0;
    if n.kind == 4 {
        len = add(&mut field, len, b"FROM ");
        len = add(&mut field, len, caller(&n));
    } else if n.kind == 3 {
        len = add(&mut field, len, if n.source != 0 {
            b"RADIO NOTICE"
        } else { b"MODEM STATUS" });
    } else {
        len = add(&mut field, len, system_facility_level(&n));
    }
    small(lcd, 2, 43, &field[..len], true);
    if n.kind == 4 || n.kind == 3 {
        let mut unknown = [0u8; 6];
        let mode = mode_name(n.source, &mut unknown);
        let mut label = [b' '; 32];
        let mut p = add(&mut label, 0, b"VIA ");
        p = add(&mut label, p, mode);
        small(lcd, 72, 43, &label[..p], true);
    }
    // All 24 preview characters fit on one 4x6 row. No slicing mid-UTF8:
    // the C resident permits only validated printable ASCII.
    small(lcd, 2, 51, &n.text[..usize::from(n.length).min(24)], true);
}

#[inline(never)]
fn draw_compose<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, app: &app::App) {
    let mut unknown = [0u8; 6];
    small(lcd, 2, 15, cstr_or(&app.inbox_reply_to, b"ALL"), true);
    small(lcd, 60, 15, mode_name(app.inbox_reply_mode, &mut unknown), true);

    let mut msg = [b'_'; 16];
    for (i, &b) in app.inbox_reply_edit.buf.iter().enumerate() {
        if b == 0 { break; }
        msg[i] = b;
    }
    small(lcd, 2, 29, &msg, true);
    let cx = 2 + (app.inbox_reply_edit.cursor.min(15) as i32) * 4;
    lcd.fill_solid(&Rectangle::new(Point::new(cx, 36), Size::new(4, 1)), BinaryColor::On).ok();
}

pub(crate) fn draw<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, app: &app::App) {
    lcd.fill_solid(&Rectangle::new(Point::new(0,0),Size::new(128,64)),
                   BinaryColor::Off).ok();
    lcd.fill_solid(&Rectangle::new(Point::new(0,0),Size::new(128,11)),
                   BinaryColor::On).ok();
    heading(lcd, if app.inbox_reply_active { "REPLY" } else { "INBOX" }, 2, 9);
    if app.inbox_reply_active {
        draw_compose(lcd, app);
    } else {
    let state = status();
    if state < 0 {
        small(lcd, 2, 25, b"NO INBOX", true);
    } else {
        let count = (state as u8).min(4);
        let unread = ((state >> 8) as u8).min(4);
        let selected = app.inbox_index.min(count.saturating_sub(1));
        let count_label = [b'0'+if count==0 {0} else {selected+1}, b'/', b'0'+count];
        small(lcd, 82, 2, &count_label, false);
        let unread_label = [b'N', b'E', b'W', b'0'+unread];
        small(lcd, 108, 2, &unread_label, false);
        if count==0 {
            small(lcd, 2, 23, b"NO NOTIFICATIONS", true);
            small(lcd, 2, 33, b"SYSTEM + RADIO", true);
        } else {
            for i in 0..count { draw_item(lcd, i, selected); }
            lcd.fill_solid(&Rectangle::new(Point::new(0,40),Size::new(128,1)),
                           BinaryColor::On).ok();
            draw_details(lcd, selected);
        }
    }
    }
    lcd.fill_solid(&Rectangle::new(Point::new(0,58),Size::new(128,6)),
                   BinaryColor::On).ok();
    small(lcd, 2, 58, if app.inbox_reply_active {
        b"0-9 MSG * MODE MENU SEND"
    } else {
        b"0 NEW * RPY MENU ACK # DEL"
    }, false);
}
