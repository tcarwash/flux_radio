#!/usr/bin/env python3
"""Install the standard Base native Inbox and one C-owned API27 resident.

Invoked by the FD6818B builder when K6_NATIVE_INBOX=1 (the normal Base
profile). Idempotent on source/archive, fail-closed on altered anchors.
The explicit K6_NATIVE_INBOX=0 compatibility profile omits these cfg hooks.
Never accesses a radio.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from k6_native_inbox_probe import apply as apply_inbox
from k6_shared_vfo_badge_probe import ANCHOR as BADGE_ANCHOR

MAIN_INIT = '''    // K6_NATIVE_INBOX_RESIDENT_BEGIN: only the opt-in host owns notifications.
    #[cfg(k6_native_inbox)]
    extern "C" {
        fn k6_shared_probe_init() -> i32;
        fn k6_shared_probe_battery(bars: u32) -> i32;
        fn k6_shared_probe_packet_failure() -> i32;
    }
    #[cfg(k6_native_inbox)]
    let shared_probe_ready = unsafe { k6_shared_probe_init() == 0 };
'''
MAIN_BATTERY = '''            #[cfg(k6_native_inbox)]
            if shared_probe_ready {
                let _ = unsafe { k6_shared_probe_battery(u32::from(app.battery_bars())) };
            }
'''
MAIN_PACKET = '''        // Host-only observation: an actual failed API27 TX generation, no text.
        #[cfg(k6_native_inbox)]
        if shared_probe_ready && due.every_100ms {
            let _ = unsafe { k6_shared_probe_packet_failure() };
        }
'''

FLAGS = (
    '--target=thumbv6m-none-eabi', '-mcpu=cortex-m0', '-mthumb',
    '-Oz', '-ffreestanding', '-fno-builtin',
    '-ffunction-sections', '-fdata-sections',
)

# TIM17 adds one guarded unread-count function to the resident's extern
# block after the native Inbox installer has run. A reused generated tree
# must retain it rather than misdiagnosing the complete installed hook.
TIM17_UNREAD_DECL = '''        #[cfg(k6_inbox_tim17_pwm)]
        fn k6_shared_vfo_unread() -> u32;
'''

def one_or_installed(s: str, marker: str, anchor: str, replacement: str) -> str:
    if marker in s:
        if s.count(marker) != 1:
            raise ValueError(f'incomplete or duplicated native resident hook: {marker}')
        if replacement in s:
            return s
        if marker == 'K6_NATIVE_INBOX_RESIDENT_BEGIN':
            # Strictly recognize only the known later TIM17 declaration. The
            # original initializer must be restored in full when it is removed.
            if (s.count(TIM17_UNREAD_DECL) == 1 and
                    replacement in s.replace(TIM17_UNREAD_DECL, '', 1)):
                return s
        raise ValueError(f'incomplete or duplicated native resident hook: {marker}')
    if s.count(anchor)!=1:
        raise ValueError(f'expected one native resident anchor: {anchor[:90]}')
    return s.replace(anchor, replacement, 1)

def patch_main(work: Path):
    main=work/'src/main.rs'
    s=main.read_text()
    if 'k6_shared_probe_init' in s and 'K6_NATIVE_INBOX_RESIDENT_BEGIN' not in s:
        raise ValueError('foreign/unguarded shared-resident initializer already present')
    s=one_or_installed(
        s,'K6_NATIVE_INBOX_RESIDENT_BEGIN',
        '    // scheduler + main loop\n    let mut scheduler = scheduler::Scheduler::new();',
        '    // scheduler + main loop\n'+MAIN_INIT+'    let mut scheduler = scheduler::Scheduler::new();')
    s=one_or_installed(
        s,'let _ = unsafe { k6_shared_probe_battery(',
        '            app.poll_battery();',
        '            app.poll_battery();\n'+MAIN_BATTERY.rstrip())
    s=one_or_installed(
        s,'let _ = unsafe { k6_shared_probe_packet_failure() };',
        '        let due = scheduler.tick();\n        #[cfg(k6_live_serial)]',
        '        let due = scheduler.tick();\n'+MAIN_PACKET.rstrip()+'\n        #[cfg(k6_live_serial)]')
    if s!=main.read_text():main.write_text(s)

# Both the factory and Designer VFO paths must draw the same resident,
# read-only indicator AFTER their background/widgets have finished.
SHARED_BADGE_CALL = '''    // K6_SHARED_VFO_BADGE_BEGIN
    #[cfg(k6_shared_vfo_badge)]
    draw_unread_badge(lcd);
    // K6_SHARED_VFO_BADGE_END
'''
SHARED_BADGE_DRAW = '''
// Resident unread count is UI-only. No action, storage or radio access.
// A solid seven-pixel status patch keeps the symbol visible over custom art.
#[cfg(k6_shared_vfo_badge)]
#[inline(never)]
pub(crate) fn draw_unread_badge<D>(lcd: &mut D)
where D: DrawTarget<Color=BinaryColor>
{
    unsafe extern "C" {
        fn k6_shared_vfo_unread() -> u32;
        fn k6_shared_vfo_last_callsign(out: *mut u8, cap: u32) -> u32;
    }
    if unsafe { k6_shared_vfo_unread() } != 0 {
        let mut cs = [0u8; 9];
        cs[0] = b'!';
        let n = unsafe { k6_shared_vfo_last_callsign(cs.as_mut_ptr().add(1), 8) } as usize;
        let total = 1 + n.min(8);
        let w = (total as u32) * 4 + 2;
        let x = 80i32 - w as i32;
        lcd.fill_solid(&Rectangle::new(Point::new(x, 0), Size::new(w, 8)), BinaryColor::Off).ok();
        if let Ok(text) = core::str::from_utf8(&cs[..total]) {
            Text::new(text, Point::new(x + 1, 6),
                      MonoTextStyle::new(&embedded_graphics::mono_font::ascii::FONT_4X6, BinaryColor::On))
                .draw(lcd).ok();
        }
    }
}
'''
THEMED_BADGE_ANCHOR = '            if !themed { draw_standby(display.as_draw_target(), &*app); }'
THEMED_BADGE_CALL = '''            if !themed { draw_standby(display.as_draw_target(), &*app); }
            // A Designer theme draws instead of factory standby. Overlay the
            // same native unread marker after its background and widgets.
            #[cfg(k6_shared_vfo_badge)]
            if themed { standby::draw_unread_badge(display.as_draw_target()); }'''

WIDGET_VFO_ANCHOR = '    draw_vfo_band(lcd, app, 1, top1);'
WIDGET_VFO_CALL = '''    #[cfg(k6_native_inbox)]
    {
        unsafe extern "C" { fn k6_widget_pane_mode() -> u32; }
        if unsafe { k6_widget_pane_mode() } != 0 {
            draw_widget_pane(lcd, app, top1);
        } else {
            draw_vfo_band(lcd, app, 1, top1);
        }
    }
    #[cfg(not(k6_native_inbox))]
    draw_vfo_band(lcd, app, 1, top1);'''

WIDGET_VFO_DRAW = '''
#[cfg(k6_native_inbox)]
#[inline(never)]
fn draw_widget_pane<D>(lcd: &mut D, app: &app::App, top: i32)
where
    D: DrawTarget<Color = BinaryColor>,
{
    unsafe extern "C" {
        fn k6_widget_pane_mode() -> u32;
        fn k6_widget_pane_format(
            rx_active: u32,
            tx_active: u32,
            peak_dbm: i32,
            out: *mut u8,
            out_cap: u32,
        ) -> i32;
        fn k6_widget_pane_preview(out: *mut u8, out_cap: u32) -> i32;
    }
    let mut buf = [0u8; 32];
    let n = unsafe {
        k6_widget_pane_format(
            app.rssi_open() as u32,
            app.is_transmitting() as u32,
            app.rssi_dbm(),
            buf.as_mut_ptr(),
            buf.len() as u32,
        )
    };
    Rectangle::new(Point::new(0, top), Size::new(128, 1))
        .into_styled(PrimitiveStyle::with_fill(BinaryColor::On))
        .draw(lcd)
        .ok();
    let mut put = |buf: &[u8], len: i32, y: i32, font: &embedded_graphics::mono_font::MonoFont<'static>| {
        if len > 0 {
            let n = (len as usize).min(buf.len() - 1);
            if let Ok(text) = core::str::from_utf8(&buf[..n]) {
                Text::new(text, Point::new(2, y), MonoTextStyle::new(font, BinaryColor::On))
                    .draw(lcd)
                    .ok();
            }
        }
    };
    put(&buf, n, top + 12, &FONT_6X10);
    let mode = unsafe { k6_widget_pane_mode() };
    if mode == 1 || mode == 3 {
        let plen = unsafe { k6_widget_pane_preview(buf.as_mut_ptr(), buf.len() as u32) };
        put(&buf, plen, top + 21, &embedded_graphics::mono_font::ascii::FONT_4X6);
    }
}
'''

WIDGET_KEY_ANCHOR = '            KeyId::Asterisk => app.key_lock = true,'
WIDGET_KEY_CALL = '''            KeyId::Asterisk => app.key_lock = true,
            #[cfg(k6_native_inbox)]
            KeyId::Digit0 => {
                unsafe extern "C" { fn k6_widget_pane_cycle() -> u32; }
                let _ = unsafe { k6_widget_pane_cycle() };
            }'''

def patch_badge(work: Path):
    p=work/'src/ui/standby.rs'
    s=p.read_text()
    if SHARED_BADGE_CALL in s:
        if (s.count(SHARED_BADGE_CALL)!=1 or
            s.count('pub(crate) fn draw_unread_badge')!=1 or
            s.count('fn k6_shared_vfo_unread() -> u32;')!=1):
            raise ValueError('partial or duplicated shared VFO badge')
        # Generated overlay already applied; validate themed call below.
    elif 'K6_SHARED_VFO_BADGE_BEGIN' in s:
        raise ValueError('ambiguous existing VFO badge; refusing to overwrite')
    else:
        if s.count(BADGE_ANCHOR)!=1 or s.count('pub fn draw_standby<')!=1:
            raise ValueError('factory VFO status anchor missing or duplicated')
        s=s.replace(BADGE_ANCHOR,BADGE_ANCHOR+SHARED_BADGE_CALL,1)
        s+=SHARED_BADGE_DRAW
        p.write_text(s)

    s = p.read_text()
    if 'draw_widget_pane(' not in s:
        if s.count(WIDGET_VFO_ANCHOR) != 1:
            raise ValueError('VFO B draw anchor missing or duplicated')
        s = s.replace(WIDGET_VFO_ANCHOR, WIDGET_VFO_CALL, 1) + WIDGET_VFO_DRAW
        p.write_text(s)

    keys = work/'src/app/keys.rs'
    ks = keys.read_text()
    if 'k6_widget_pane_cycle' not in ks:
        if ks.count(WIDGET_KEY_ANCHOR) != 1:
            raise ValueError('Long Key0 widget anchor missing or duplicated')
        keys.write_text(ks.replace(WIDGET_KEY_ANCHOR, WIDGET_KEY_CALL, 1))

    ui=work/'src/ui/mod.rs'
    code=ui.read_text()
    if THEMED_BADGE_CALL in code:
        if code.count(THEMED_BADGE_CALL)!=1:
            raise ValueError('duplicated Designer badge draw path')
        return
    if 'standby::draw_unread_badge(' in code:
        raise ValueError('foreign Designer badge draw path')
    if code.count(THEMED_BADGE_ANCHOR)!=1:
        raise ValueError('Designer VFO dispatch anchor missing or duplicated')
    ui.write_text(code.replace(THEMED_BADGE_ANCHOR,THEMED_BADGE_CALL,1))

def link_c(work: Path, source: str, name: str):
    archive=work/'lib/libsotto_k6.a'
    obj=work/'lib'/f'{name}.o'
    diagnostics = (['-DK6_INBOX_SERIAL_TEST=1']
                   if source == 'k6_shared_resident_probe.c'
                   and os.environ.get('K6_INBOX_SERIAL_TEST') == '1' else [])
    # Keep the shared C Inbox resident in the same LTO mode as the loader.
    # The Rust runtime and compiler builtins are still linked normally.
    lto_mode = os.environ.get('K6_C_LTO', '0')
    if lto_mode not in ('0', '1', '2'):
        raise ValueError('K6_C_LTO must be 0, 1, or 2')
    lto = (['-flto=thin'] if lto_mode == '1' else
           ['-flto=full'] if lto_mode == '2' else [])
    subprocess.run(['clang',*FLAGS,*lto,*diagnostics,'-I',str(ROOT/'c/k6/mod'),
        '-c',str(ROOT/'c/k6/mod'/source),'-o',str(obj)],check=True)
    subprocess.run(['llvm-ar','r',str(archive),str(obj)],check=True)
    subprocess.run(['llvm-ar','s',str(archive)],check=True)

def apply(work: Path):
    if work.name!='aura-fd6818b-port' or work.parent.name!='build':
        raise ValueError('builder-only: expected pinned Aura generated host directory')
    entry_work=work
    work=work.resolve()
    needed=['src/main.rs','src/app/pager.rs','src/app/keys.rs',
            'src/ui/standby.rs','lib/libsotto_k6.a']
    if not all((work/name).is_file() for name in needed):
        raise ValueError('incomplete generated Aura host/archive')
    if '#[link_name = "K6_SHARED_RESIDENT"]' not in (work/'src/app/pager.rs').read_text():
        raise ValueError('Rust API27 C-owned packet prefix is missing')
    # No filesystem mutation until critical source and archive preflight pass.
    patch_main(work)
    patch_badge(work)
    link_c(work,'k6_shared_resident_probe.c','k6_shared_resident_probe')
    link_c(work,'k6_shared_vfo_readout.c','k6_shared_vfo_readout')
    apply_inbox(entry_work,builder=True)
    members=subprocess.check_output(['llvm-ar','t',str(work/'lib/libsotto_k6.a')],
                                     text=True).splitlines()
    for name in ('k6_shared_resident_probe.o','k6_shared_vfo_readout.o',
                 'k6_native_inbox_host.o'):
        if members.count(name)!=1:
            raise ValueError('exactly one resident C object required: '+name)
    print('native inbox linked: one 976-byte C owner, VFO marker, local-key UI')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path)
    apply(parser.parse_args().work)
