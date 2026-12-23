#!/usr/bin/env python3
"""Serve passive live requests while a foreground module runs (remote UI).

A synchronous module owns the CPU, so the main-loop live detector is silent
until it returns. This overlay calls cps::live::module_service at the
checkpoints a module already makes: after each lcd_flush (on the LCD
callback stack) and, only when a UART byte is waiting, from key_down,
key_poll and cancel_poll (switching to that same LCD callback stack). It
never runs while the module transmits, never touches exclusive KISS mode,
and adds no module API fields or levels. Runs after apply-live-serial.py
and apply-remote-ui.py; refuses unknown anchors.
"""
import os
from pathlib import Path

root = Path(os.environ.get("K6_REMOTE_UI_SOURCE_ROOT", str(
    Path(__file__).parent / "build/aura-fd6818b-port/src")))
pager = root / "app/pager.rs"
ui = root / "ui/mod.rs"
CFG = '#[cfg(all(k6_remote_ui, k6_live_serial, feature = "spilib"))]'


def insert_after(path: Path, anchor: str, addition: str, marker: str):
    data = path.read_text()
    if marker in data:
        return
    if data.count(anchor) != 1:
        raise SystemExit(f"module live overlay anchor mismatch: {path}: {anchor[:90]!r}")
    path.write_text(data.replace(anchor, anchor + addition, 1))


def insert_before(path: Path, anchor: str, addition: str, marker: str):
    data = path.read_text()
    if marker in data:
        return
    if data.count(anchor) != 1:
        raise SystemExit(f"module live overlay anchor mismatch: {path}: {anchor[:90]!r}")
    path.write_text(data.replace(anchor, addition + anchor, 1))


helpers = CFG + '''
static mut MOD_LIVE_BUSY: bool = false;

/// Serve cable requests for the running module. Called on the LCD callback
/// stack only; skipped while the module is keyed so TX timing never waits.
''' + CFG + '''
fn mod_live_service_here(first: Option<u8>) {
    let c = unsafe { &*addr_of!(MOD_CTX) };
    if c.app.is_null() || c.tx { return; }
    let app = unsafe { &mut *c.app };
    unsafe { MOD_LIVE_BUSY = true; }
    crate::cps::live::module_service(app, false, first);
    unsafe { MOD_LIVE_BUSY = false; }
}

''' + CFG + '''
unsafe extern "C" fn mod_live_call_host(arg: *mut core::ffi::c_void) {
    mod_live_service_here(Some(arg as usize as u8));
}

/// From the module's own stack (key calls, cancel_poll): one cheap UART
/// check, and a switch to the LCD callback stack only when a byte waits.
''' + CFG + '''
fn mod_live_poll() {
    if unsafe { MOD_LIVE_BUSY } || unsafe { (*addr_of!(MOD_CTX)).tx }
        || !crate::cps::live::module_active() || crate::hal::uart::binary_mode() { return; }
    let Some(b) = crate::hal::uart::take_byte() else { return; };
    unsafe {
        ffi::km_call_host_stack(mod_live_call_host, b as usize as *mut core::ffi::c_void,
            module_lcd_stack_top());
    }
}

/// A virtual key from the cable, as a short "key held" pulse on the key
/// calls: they return 2 + its live key index (a physical key stays 1), so a
/// module that scans the keypad itself can still tell which key it was.
/// V/M and A/B also return to Aura's VFO screen, as physical ones do here.
''' + CFG + '''
fn mod_live_key() -> Option<u8> {
    crate::cps::live::module_reads_keys();
    mod_live_poll();
    let k = crate::cps::live::module_key_held()?;
    if k == 16 || k == 17 {
        unsafe { core::ptr::write_volatile(core::ptr::addr_of_mut!(MOD_EXIT_TO_AURA), true) };
    }
    Some(k)
}

'''
insert_before(pager, "unsafe extern \"C\" fn mod_lcd_flush() -> i32 {\n", helpers,
              "fn mod_live_service_here(")

# After a flush the module's screen state is complete: serve on that stack.
insert_after(pager, "    unsafe { *addr_of_mut!(MOD_LCD_RESULT) = result };\n",
             "    " + CFG + "\n    mod_live_service_here(None);\n",
             "    mod_live_service_here(None);\n")

key_down = '''unsafe extern "C" fn mod_key_down() -> i32 {
    if unsafe { mod_power_off_requested() } { return 1; }
'''
insert_after(pager, key_down, "    " + CFG + "\n    if let Some(k) = mod_live_key() { return 2 + k as i32; }\n",
             "    if let Some(k) = mod_live_key() { return 2 + k as i32; }\n    mod_tx_guard();\n    let (app, syst)")

key_poll = '''#[cfg(not(feature = "lean"))]
unsafe extern "C" fn mod_key_poll() -> i32 {
    if unsafe { mod_power_off_requested() } { return 1; }
'''
insert_after(pager, key_poll, "    " + CFG + "\n    if let Some(k) = mod_live_key() { return 2 + k as i32; }\n",
             "    if let Some(k) = mod_live_key() { return 2 + k as i32; }\n    mod_tx_guard();\n    let gb")

insert_before(pager, "    {return crate::cps::live::cancel_poll();}\n",
              "    " + CFG + "\n    mod_live_poll();\n", "    mod_live_poll();\n    {return crate::cps::live::cancel_poll();}")

insert_before(pager, '''    #[cfg(feature = "blowfang-host")]
    paint_free_ram(); // refresh the MSP watermark immediately before switching stacks
''', "    " + CFG + "\n    crate::cps::live::module_begin();\n", "crate::cps::live::module_begin();")

insert_after(pager, '''    let ret = unsafe { ffi::km_run_on_stack(arena::base(), &MOD_API, module_stack_top()) };
''', "    " + CFG + "\n    crate::cps::live::module_end();\n", "crate::cps::live::module_end();")

draw = '''/// A running module's screen, one 8-row page, for the live cable screenshot:
/// the same picture its lcd_flush sends to the display.
#[cfg(all(k6_remote_ui, feature = "spilib"))]
pub fn draw_running_module_page(buf: &mut [u8; 128], page: u8) {
    let s = unsafe { &*core::ptr::addr_of!(app::pager::MOD_SCREEN) };
    pager::draw_mod_page(buf, page, s);
}

'''
insert_before(ui, "#[cfg(any(not(feature = \"lean\"), feature = \"blowfang-host\"))]\nunsafe fn refresh_mod_screen",
              draw, "pub fn draw_running_module_page(")
print("Applied live service for running modules")
