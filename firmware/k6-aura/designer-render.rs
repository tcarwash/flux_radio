// Compiled K6T v10 standby renderer. Pre-baked ST7565 base frames + sprite blits.
// Cache validated metadata; production install/selection must invalidate it.
use super::{theme_reader, standby};
use crate::app::App;
use embedded_graphics::{pixelcolor::BinaryColor, prelude::*, image::{Image,ImageRaw}};
const BENCH_SLOT: u32 = TEST_SLOT;
fn slot(selection:u8)->u32 {
    match selection{0=>BENCH_SLOT,2..=33=>u32::from(selection-2),_=>255}
}
static mut CACHE_SLOT:u32=255;
static mut RECORDS:[u8;170]=[0;170];
static mut FONT:[u8;132]=[0;132];
static mut CACHED: Option<theme_reader::Theme> = None;
static mut CHECKED: bool = false;
// Packed-store location of the cached theme, resolved once per validation.
// Per-frame reads must not rescan the library directory (it costs several
// times the whole standby frame and starves key handling).
#[cfg(k6_user_store)]
static mut CACHE_LOC: (u32, u32) = (0, 0);

fn read(app: &mut App, slot:u32, off: u16, dst: &mut [u8]) -> bool {
    app.designer_read(0x110000 + slot * 0x4000 + u32::from(off), dst)
}

// All of these caches are owned by the single-threaded UI; cable sessions
// invalidate them before returning to the UI, including raw library restores.
static mut NAME_SLOT:u32=255;
static mut NAME:[u8;14]=[0;14];
static mut NAME_LEN:u8=0;
static mut NAME_VALID:bool=false;

pub(crate) fn reset() { unsafe {
    CACHED = None; CHECKED = false; NAME_SLOT=255; NAME_VALID=false;
} }

// Resolve the packed directory once per validation, not once per 48-byte
// CRC/structure chunk. The legacy fixed-slot reader remains unchanged.
pub(crate) fn open_theme(app:&mut App,slot:u32)->Option<theme_reader::Theme>{
    #[cfg(k6_user_store)]
    {
        let (base,len)=app.designer_location(slot)?;
        theme_reader::open(&mut |off,dst|u32::from(off)+dst.len() as u32<=len &&
            app.designer_read(base+u32::from(off),dst))
    }
    #[cfg(not(k6_user_store))]
    {theme_reader::open(&mut |off,dst|read(app,slot,off,dst))}
}

#[inline(never)]
fn frame_read(app: &mut App, slot: u32, off: u16, dst: &mut [u8]) -> bool {
    #[cfg(k6_user_store)]
    {
        let _ = slot;
        let (base, len) = unsafe { CACHE_LOC };
        u32::from(off) + dst.len() as u32 <= len && app.designer_read(base + u32::from(off), dst)
    }
    #[cfg(not(k6_user_store))]
    { read(app, slot, off, dst) }
}

fn read_table(app: &mut App, slot: u32, base_off: u16, buf: &mut [u8], step: usize) -> bool {
    for (i, chunk) in buf.chunks_mut(step).enumerate() {
        if !frame_read(app, slot, base_off + (i * step) as u16, chunk) { return false; }
    }
    true
}

pub(crate) fn theme_label(app:&mut App,w:&mut dyn core::fmt::Write){
    let v=app.settings().theme_selection;
    if v<=1 {let _=w.write_str("FACTORY");return;}
    let slot=u32::from(v-2);
    unsafe {
        if NAME_SLOT!=slot {
            NAME_SLOT=slot; NAME_LEN=0; NAME_VALID=false;
            let t=if CHECKED && CACHE_SLOT==slot {CACHED} else {open_theme(app,slot)};
            if let Some(t)=t {
                NAME_VALID=true;
                if t.name_len>0 {
                    let mut buf=[0u8;14];
                    if read(app,slot,theme_reader::NAME_OFF,&mut buf[..usize::from(t.name_len)]) {
                        NAME=buf; NAME_LEN=t.name_len;
                    }
                }
            }
        }
        if !NAME_VALID {let _=w.write_str("FACTORY");}
        else {
            let label = if NAME_LEN != 0 {
                let bytes = &*core::ptr::addr_of!(NAME);
                crate::out::display_text(&bytes[..usize::from(NAME_LEN)]).ok()
            } else { None };
            if let Some(label) = label { let _ = w.write_str(label); }
            else { let _ = w.write_str("SLOT "); crate::ui::decimal_field(w, slot, 1, b'0'); }
        }
    }
}

#[cfg(k6_designer_page)]
#[inline(never)]
fn run_designer_page(app: &mut App, slot: u32, ext_ops: u8) {
    if ext_ops == 0 { return; }
    let mut ops = [0u8; 96];
    let byte_len = usize::from(ext_ops.min(16)) * 6;
    if !read(app, slot, theme_reader::EXT_OFF, &mut ops[..byte_len]) { return; }
    let state: [i32; 4] = [
        i32::from(app.rssi_dbm()),
        i32::from(app.s_meter_level()),
        i32::from(app.mic_level()),
        i32::from(app.battery_bars()),
    ];
    let Some(dst) = crate::app::chanmgr::load_system_page(app, 21, 1) else { return; };
    let fb = core::ptr::addr_of_mut!(crate::MODULE_PAGE_BUFFER_STORAGE).cast::<u8>();
    unsafe {
        let f: unsafe extern "C" fn(*mut u8, *const u8, u32, *const i32) -> i32 =
            core::mem::transmute(core::ptr::read_unaligned(dst.add(24).cast::<u32>()));
        let _ = f(fb, ops.as_ptr(), u32::from(ext_ops.min(16)), state.as_ptr());
        crate::restore_module_page_buffer(fb);
    }
}

#[inline(never)]
pub fn draw<D: DrawTarget<Color = BinaryColor>>(lcd: &mut D, app: &mut App) -> bool {
    let slot=slot(app.settings().theme_selection);
    if slot >= 32 || app.tx_prohibited() ||
        app.no_channels_notice() || app.ani_caller_id().is_some() { return false; }
    let theme = unsafe {
        if !CHECKED || CACHE_SLOT!=slot {
            CACHE_SLOT=slot;
            CACHED = open_theme(app,slot);
            #[cfg(k6_user_store)]
            { CACHE_LOC = app.designer_location(slot).unwrap_or((0, 0)); }
            if let Some(t)=CACHED {
                if !read_table(app, slot, theme_reader::FLAT_OFF, &mut (&mut *core::ptr::addr_of_mut!(RECORDS))[..if t.separate_names {170} else {160}], 40)
                    || (t.has_font && !read_table(app, slot, theme_reader::FONT_OFF, &mut *core::ptr::addr_of_mut!(FONT), 44))
                {
                    CACHED = None;
                }
            }
            CHECKED = true;
        }
        CACHED
    };
    let Some(theme) = theme else { return false; };
    // Digit entry is drawn inside the theme's own widgets. The DTMF dial string
    // is wider than any widget, so it still uses the factory screen.
    if app.dtmf_dial_active() { return false; }
    let bars = app.battery_bars().min(4);
    let mut glyph = [0u8;24];
    if theme.has_battery &&
        !frame_read(app,slot,theme_reader::BATTERY_OFF + u16::from(bars)*24,&mut glyph) {
        reset(); return false;
    }
    let tx = app.is_transmitting();
    let meter_level = if tx || app.audio_open() {
        if tx { ((u16::from(app.mic_level()) * 13 + 127) / 255) as u8 }
        else { app.s_meter_level().min(13) }
    } else { 0 };
    let mut meter_spr = [0u8;72];
    if meter_level > 0 {
        let off = theme_reader::METER_OFF + u16::from(meter_level - 1) * 72;
        if !read_table(app, slot, off, &mut meter_spr, 36) {
            reset(); return false;
        }
    }
    // Stream pre-composited ST7565 page-major VFO A/B base frame directly.
    let frame_off = if app.master_index() == 0 {
        theme_reader::FRAME_A_OFF
    } else {
        theme_reader::FRAME_B_OFF
    };
    // Diff against the live page buffer and redraw only changed columns, so the
    // ST7565 driver keeps its per-column dirty ranges instead of re-sending the
    // whole 1 KiB frame on every standby pass.
    let fb = core::ptr::addr_of!(crate::MODULE_PAGE_BUFFER_STORAGE).cast::<u8>();
    let mut row = [0u8; 128];
    for page in 0..8usize {
        if !frame_read(app, slot, frame_off + (page as u16) * 128, &mut row) {
            reset();
            lcd.clear(BinaryColor::Off).ok();
            return false;
        }
        for (x, &new) in row.iter().enumerate() {
            // BufferPage<128> lays out as {dirty: Option<(usize,usize)>, data: [u8;128]}:
            // 140 bytes per page with data at +12 (same assumption as the module page view).
            if unsafe { *fb.add(page * 140 + 12 + x) } == new { continue; }
            let _ = lcd.draw_iter((0..8i32).map(|b| Pixel(
                Point::new(x as i32, page as i32 * 8 + b),
                if new & (1 << b) != 0 { BinaryColor::On } else { BinaryColor::Off },
            )));
        }
    }

    let modes=[standby::mode_fields(app,0),standby::mode_fields(app,1)];
    let records=unsafe{&*core::ptr::addr_of!(RECORDS)};
    let font=unsafe{&*core::ptr::addr_of!(FONT)};
    for chunk in records[..if theme.separate_names {170}else{160}].chunks_exact(5) {
        let w:&[u8;5]=chunk.try_into().unwrap();
        standby::draw_flat_widget(lcd,app,w,&theme,&glyph,&meter_spr,meter_level>0,font,&modes);
    }
    #[cfg(k6_designer_page)]
    run_designer_page(app, slot, theme.ext_ops);
    true
}

// Only the logo in the built-in splash is replaced; user boot bitmap wins.
pub(crate) fn boot_logo<D: DrawTarget<Color=BinaryColor>>(lcd: &mut D, storage: &mut crate::device::storage::Storage,selection:u8) {
    let slot=slot(selection);
    if slot >= 32 {return;}
    let base = 0x110000 + slot*0x4000;
    let theme=theme_reader::open(&mut |off,dst| storage.norflash.read_bytes_checked(base+u32::from(off),dst));
    unsafe { CACHED=theme; CHECKED=false; CACHE_SLOT=slot; }
    let Some(t)=theme else {return;};
    if t.splash == 0 { return; }
    let mut pixels=[0u8;32];
    if !storage.norflash.read_bytes_checked(base+u32::from(theme_reader::SPLASH_OFF), &mut pixels) {return;}
    let image=ImageRaw::<BinaryColor>::new(&pixels,16);
    Image::new(&image,Point::new(20,8)).draw(lcd).ok();
}
