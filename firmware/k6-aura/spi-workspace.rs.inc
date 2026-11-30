// SPIWS_API32_BEGIN
// Experimental one-sector, append-only ephemeral workspace. Only module
// foreground can call it, and only with a signed K6RS declaration.
// The final system-bank sector is NOT part of KUL2 or PXK6 cards.
// No automatic erase/format: unknown bytes or another build's header
// make the service refuse without touching any SPI bytes.
#[cfg(k6_spi_workspace)]
const WS_BASE: u32 = 0x1ff000;
#[cfg(k6_spi_workspace)]
const WS_CAP: u32 = 4080;
#[cfg(k6_spi_workspace)]
static mut WS_OPEN: bool = false;
#[cfg(k6_spi_workspace)]
static mut WS_USED: bool = false;
#[cfg(k6_spi_workspace)]
static mut WS_SIZE: u16 = 0;
#[cfg(k6_spi_workspace)]
static mut WS_WRITTEN: u16 = 0;
#[cfg(k6_spi_workspace)]
static mut WS_ERASES_BOOT: u8 = 0;

#[cfg(k6_spi_workspace)]
fn ws_header() -> [u8;16] {
    extern "C" { static k6_build_id: [u8;8]; }
    let mut hdr = [0u8;16];
    hdr[..4].copy_from_slice(b"K6WS");
    hdr[4] = 1;
    hdr[8..].copy_from_slice(unsafe { &*core::ptr::addr_of!(k6_build_id) });
    hdr
}

#[cfg(k6_spi_workspace)]
fn ws_declared_capacity() -> usize {
    let a = arena::base();
    let len = unsafe { u16::from_le_bytes([*a.add(4),*a.add(5)]) } as usize;
    if len < 16 {return 0;}
    let p = unsafe { a.add(16) };
    let suffix = if len >= 40
        && unsafe {core::slice::from_raw_parts(p.add(len-24),8)} == b"K6AUTO1\0"
        {24} else {0};
    let d = unsafe {p.add(len-suffix-16)};
    if unsafe {core::slice::from_raw_parts(d,4)} != b"K6RS"
        || unsafe {*d.add(4)!=1 || *d.add(5)!=0} {return 0;}
    for j in 10..16 {
        if unsafe {*d.add(j)} != 0 {return 0;}
    }
    (unsafe {*d.add(8)} as usize) | ((unsafe {*d.add(9)} as usize) << 8)
}

#[cfg(k6_spi_workspace)]
unsafe fn ws_allowed() -> bool {
    let c = &*addr_of!(MOD_CTX);
    let gpioa = &*kd32f328_pac::Gpioa::ptr();
    !c.app.is_null() && !c.tx && !mod_power_off_requested()
        && crate::board::read_ptt(gpioa)
        && !(*c.app).is_transmitting()
}

#[cfg(k6_spi_workspace)]
fn ws_pointer(p: *const u8, n: u32) -> bool {
    let addr = p as usize;
    let begin = unsafe { (*addr_of!(MOD_CTX)).scratch };
    addr >= begin && n > 0 && n <= 128
        && addr.checked_add(n as usize).is_some_and(|last| last <= scratch_end())
}

#[cfg(k6_spi_workspace)]
unsafe extern "C" fn mod_workspace_open(bytes:u32) -> i32 {
    if !ws_allowed() || WS_USED || bytes==0 || bytes>WS_CAP
        || bytes as usize > ws_declared_capacity() {return -1;}
    WS_USED = true; // any failure consumes this module's sole open
    let (app,_) = mod_ctx();
    let nor = &mut app.storage.norflash;
    let mut hdr = [0u8;16];
    if !nor.read_bytes_checked(WS_BASE,&mut hdr) {return -1;}
    if hdr == ws_header() {
        if WS_ERASES_BOOT >= 16 {return -1;}
        WS_ERASES_BOOT += 1;
        nor.erase_sector(WS_BASE);
    } else if hdr != [0xffu8;16] {
        // A system page, unknown legacy data, or another-build workspace.
        return -1;
    }
    // Blank header alone is insufficient: old payload may start later.
    let mut block = [0u8;64];
    for off in (0..4096u32).step_by(64) {
        if !nor.read_bytes_checked(WS_BASE+off,&mut block)
            || block.iter().any(|&b|b != 0xff) {return -1;}
    }
    let want = ws_header();
    nor.write_bytes(WS_BASE,&want);
    if !nor.read_bytes_checked(WS_BASE,&mut hdr) || hdr!=want {return -1;}
    WS_SIZE = bytes as u16;
    WS_WRITTEN = 0;
    WS_OPEN = true;
    0
}

#[cfg(k6_spi_workspace)]
unsafe extern "C" fn mod_workspace_read(off:u32, dst:*mut u8, n:u32)->i32 {
    if !ws_allowed() || !WS_OPEN || !ws_pointer(dst,n)
        || off > WS_SIZE as u32 || n > WS_SIZE as u32-off {return -1;}
    let (app,_) = mod_ctx();
    if app.storage.norflash.read_bytes_checked(
        WS_BASE+16+off, core::slice::from_raw_parts_mut(dst,n as usize)) {0} else {-1}
}

#[cfg(k6_spi_workspace)]
unsafe extern "C" fn mod_workspace_write(off:u32,src:*const u8,n:u32)->i32 {
    if !ws_allowed() || !WS_OPEN || !ws_pointer(src,n)
        || off != WS_WRITTEN as u32
        || off > WS_SIZE as u32 || n > WS_SIZE as u32-off {return -1;}
    let (app,_) = mod_ctx();
    let nor=&mut app.storage.norflash;
    let data=core::slice::from_raw_parts(src,n as usize);
    nor.write_bytes(WS_BASE+16+off,data);
    let mut check=[0u8;64];
    for (i,part) in data.chunks(64).enumerate() {
        if !nor.read_bytes_checked(WS_BASE+16+off+(i*64) as u32,
                                   &mut check[..part.len()])
           || &check[..part.len()]!=part {
            WS_OPEN=false;
            return -1;
        }
    }
    WS_WRITTEN += n as u16;
    0
}

#[cfg(k6_spi_workspace)]
unsafe extern "C" fn mod_workspace_close() {
    WS_OPEN=false;
    WS_SIZE=0;
    WS_WRITTEN=0;
}
// SPIWS_API32_END
#[cfg(k6_spi_workspace)]
unsafe extern "C" fn ws_no_resource_open(_:u32)->i32 {-1}
#[cfg(k6_spi_workspace)]
unsafe extern "C" fn ws_no_resource_read(_:u32,_:u32,_:*mut u8,_:u32)->i32 {-1}
#[cfg(k6_spi_workspace)]
unsafe extern "C" fn ws_no_fsk_async(_:u32,_:*const u16,_:u32)->i32 {-1}
#[cfg(k6_spi_workspace)]
unsafe extern "C" fn ws_no_mic(_:u32,_:*mut u8,_:u32)->i32 {-1}
#[cfg(k6_spi_workspace)]
unsafe extern "C" fn ws_no_rx4800(_:u32,_:*mut u16,_:u32)->i32 {-1}
