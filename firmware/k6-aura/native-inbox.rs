// Native, local-key-only shared inbox. No module, serial, SPI or TX API.
// The C-owned resident validates and copies exactly one notice per draw.
use crate::app;
use embedded_graphics::mono_font::{ascii::FONT_6X10, MonoTextStyle};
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
    source: u16,
    kind: u8,
    action: u8,
    unread: u8,
    length: u8,
    callsign: [u8; 8],
    text: [u8; 24],
}

unsafe extern "C" {
    fn k6_inbox_status() -> i32;
    fn k6_inbox_copy(index: u32, out: *mut Notice) -> i32;
    fn k6_inbox_local_action(sequence: u32, requested: u32) -> i32;
}

#[inline(never)]
pub(crate) fn status() -> i32 { unsafe { k6_inbox_status() } }

#[inline(never)]
pub(crate) fn local_action(index: u8, requested: u32) -> bool {
    if requested != 1 && requested != 4 { return false; }
    let mut snapshot = core::mem::MaybeUninit::<Notice>::uninit();
    if unsafe { k6_inbox_copy(u32::from(index), snapshot.as_mut_ptr()) } != 0 {
        return false;
    }
    let notice = unsafe { snapshot.assume_init() };
    notice.sequence != 0 &&
        unsafe { k6_inbox_local_action(notice.sequence, requested) } == 0
}

// Keep the compact glyph walker out of each separate Inbox label.
// Every caller retains its original text, coordinates and order.
#[inline(never)]
fn put_line<D>(lcd: &mut D, label: &str, x: i32, y: i32)
where D: DrawTarget<Color = BinaryColor> {
    let style = MonoTextStyle::new(&FONT_6X10, BinaryColor::On);
    Text::new(label, Point::new(x, y), style).draw(lcd).ok();
}

pub(crate) fn draw<D>(lcd: &mut D, app: &app::App)
where D: DrawTarget<Color = BinaryColor> {
    lcd.fill_solid(&Rectangle::new(Point::new(0,0),Size::new(128,64)),
                   BinaryColor::Off).ok();
    let status=status();
    if status<0 {
        put_line(lcd,"INBOX UNAVAILABLE",1,10);
        put_line(lcd,"EXIT: BACK",1,60);
        return;
    }
    let count=(status as u8).min(4);
    let unread=((status>>8) as u8).min(4);
    let mut header=*b"INBOX 0/0  NEW 0    ";
    let chosen=app.inbox_index.min(count.saturating_sub(1));
    header[6]=b'0'+if count==0 {0} else {chosen+1};
    header[8]=b'0'+count;
    header[15]=b'0'+unread;
    put_line(lcd,unsafe{core::str::from_utf8_unchecked(&header)},1,10);
    if count==0 {
        put_line(lcd,"NO NOTIFICATIONS",1,30);
    } else {
        let mut snapshot=core::mem::MaybeUninit::<Notice>::uninit();
        if unsafe{k6_inbox_copy(u32::from(chosen),snapshot.as_mut_ptr())} == 0 {
            let n=unsafe{snapshot.assume_init()};
            let label=match n.kind {
                1=>"SYSTEM", 2=>"SYSTEM ERROR", 3=>"MODEM", 4=>"MESSAGE", _=>"UNKNOWN"
            };
            put_line(lcd,label,1,20);
            if n.kind==4 {
                let end=n.callsign.iter().position(|b| *b==0).unwrap_or(8);
                let call=unsafe{core::str::from_utf8_unchecked(&n.callsign[..end])};
                put_line(lcd,call,78,20);
            }
            let len=(n.length as usize).min(24);
            let first=len.min(20);
            put_line(lcd,unsafe{core::str::from_utf8_unchecked(&n.text[..first])},1,31);
            if len>first {
                put_line(lcd,unsafe{core::str::from_utf8_unchecked(&n.text[first..len])},1,42);
            }
            if n.unread!=0 {
                put_line(lcd,"NEW",103,42);
            }
        } else {
            put_line(lcd,"BAD NOTICE",1,30);
        }
    }
    put_line(lcd,"MENU ACK   # DELETE",1,52);
    put_line(lcd,"UP/DN   EXIT BACK",1,62);
}
