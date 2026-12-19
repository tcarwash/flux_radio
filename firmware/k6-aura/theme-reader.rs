// K6T v10 compiled data-only reader. Fixed offsets; no allocation or executable code.
// Shared between host tests and FD6818B; caller owns the slot and its read callback.
pub const MAX_BYTES: u16 = 8192;
const HEADER: u16 = 12;

pub const NAME_OFF: u16 = 22;
pub const MARKER_OFF: u16 = 36;
pub const SPLASH_OFF: u16 = 44;
pub const BATTERY_OFF: u16 = 76;
pub const METER_OFF: u16 = 196;
pub const FONT_OFF: u16 = 1132;
pub const FRAME_A_OFF: u16 = 1264;
pub const FRAME_B_OFF: u16 = 2288;
pub const FLAT_OFF: u16 = 3312;
pub const EXT_OFF: u16 = 3482;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Theme {
    pub flags: u8,
    pub font: u8,
    pub inset: u8,
    pub meter: u8,
    pub splash: u8,
    pub has_battery: bool,
    pub has_font: bool,
    pub separate_names: bool,
    pub name_len: u8,
    pub ext_ops: u8,
    pub marker: [u8; 8],
}

// The embedded build shares the CRC implementation with the loader and KUL2.
// Host reader fixtures compile standalone, without the firmware C archive.
#[cfg(k6_shared_crc32)]
fn crc_chunk(crc: u32, data: &[u8]) -> u32 {
    extern "C" { fn k6_crc32(crc: u32, data: *const u8, n: usize) -> u32; }
    unsafe { k6_crc32(crc, data.as_ptr(), data.len()) }
}
#[cfg(not(k6_shared_crc32))]
fn crc_chunk(crc: u32, data: &[u8]) -> u32 {
    let mut crc = !crc;
    for &b in data {
        crc ^= u32::from(b);
        for _ in 0..8 { crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1)); }
    }
    !crc
}

#[inline(never)]
fn has_ink(
    read: &mut dyn FnMut(u16, &mut [u8]) -> bool, mut at: u16, len: u16, buf: &mut [u8; 48],
) -> Option<bool> {
    let stop = at.checked_add(len)?;
    let mut ink = false;
    while at < stop {
        let n = usize::from((stop - at).min(48));
        if !read(at, &mut buf[..n]) { return None; }
        for &b in &buf[..n] { ink |= b != 0; }
        at += n as u16;
    }
    Some(ink)
}

#[inline(never)]
fn check_envelope(read: &mut dyn FnMut(u16, &mut [u8]) -> bool) -> Option<(u8, u16)> {
    let mut header = [0u8; 12];
    if !read(0, &mut header) || &header[..3] != b"K6T" || !(6..=10).contains(&header[3])
        || header[6] != 1 || header[7] != 0 { return None; }
    let end = HEADER.checked_add(u16::from_le_bytes([header[4], header[5]]))?;
    if end > MAX_BYTES || end < 35 { return None; }
    let expected = u32::from_le_bytes([header[8], header[9], header[10], header[11]]);
    let mut buf = [0u8; 48];
    let mut crc = 0u32;
    let mut at = HEADER;
    while at < end {
        let n = usize::from((end - at).min(48));
        if !read(at, &mut buf[..n]) { return None; }
        crc = crc_chunk(crc, &buf[..n]);
        at += n as u16;
    }
    if crc != expected { return None; }
    Some((header[3], end))
}

// Allows typed cable removal of legacy v6..v9 slots as well as compiled v10 slots.
pub fn valid_envelope(read: &mut dyn FnMut(u16, &mut [u8]) -> bool) -> bool {
    check_envelope(read).is_some()
}

// Validate integrity and compiled v10 structure before exposing metadata.
// Largest read chunk is 48 bytes; no borrowing of the shared module arena.
#[inline(never)]
pub fn open(read: &mut dyn FnMut(u16, &mut [u8]) -> bool) -> Option<Theme> {
    let (ver, end) = check_envelope(read)?;
    if ver != 10 || end < EXT_OFF { return None; }
    let mut buf = [0u8; 48];
    if !read(HEADER, &mut buf[..32]) { return None; }
    let flags = buf[0];
    let font = buf[1];
    let inset = buf[2];
    let meter = buf[3];
    let splash = buf[4];
    let has_battery = buf[5];
    let has_font = buf[6];
    let separate_names = buf[7];
    let name_len = buf[8];
    let ext_ops = buf[9];
    if flags > 3 || font > 1 || inset > 3 || meter > 3 || splash > 3
        || has_battery > 1 || has_font > 1 || separate_names > 1
        || name_len > 14 || ext_ops > 16
        || EXT_OFF.checked_add(u16::from(ext_ops) * 6)? > end
    {
        return None;
    }
    let nlen = usize::from(name_len);
    let name = &buf[10..24];
    if name[nlen..].iter().any(|&b| b != 0)
        || name[..nlen].iter().any(|b| !b.is_ascii_alphanumeric() && !matches!(*b, b' ' | b'_' | b'-'))
        || (nlen != 0 && !name[..nlen].iter().any(|b| b.is_ascii_alphanumeric()))
    {
        return None;
    }
    let mut marker = [0u8; 8];
    marker.copy_from_slice(&buf[24..32]);
    if marker.iter().any(|&b| b & 1 != 0) { return None; }

    let splash_ink = has_ink(read, SPLASH_OFF, 32, &mut buf)?;
    if (splash != 0) != splash_ink { return None; }

    if has_battery == 0 {
        if has_ink(read, BATTERY_OFF, 120, &mut buf)? { return None; }
    } else {
        for i in 0..5u16 {
            if !read(BATTERY_OFF + i * 24, &mut buf[..24])
                || !buf[..24].iter().any(|&b| b != 0)
                || buf[2..24].iter().step_by(3).any(|&b| b & 127 != 0)
            {
                return None;
            }
        }
    }

    let mut meter_ink = false;
    for i in 0..26u16 {
        if !read(METER_OFF + i * 36, &mut buf[..36]) { return None; }
        for (j, &b) in buf[..36].iter().enumerate() {
            if j % 9 == 8 && (b & 127 != 0) { return None; }
            meter_ink |= b != 0;
        }
    }
    if !meter_ink { return None; }

    if has_font == 0 {
        if has_ink(read, FONT_OFF, 132, &mut buf)? { return None; }
    } else {
        for i in 0..11u16 {
            if !has_ink(read, FONT_OFF + i * 12, 12, &mut buf)? { return None; }
        }
    }

    if flags == 0 && marker == [0; 8]
        && (!has_ink(read, FRAME_A_OFF, 1024, &mut buf)? || !has_ink(read, FRAME_B_OFF, 1024, &mut buf)?)
    {
        return None;
    }

    let count = if separate_names != 0 { 34u8 } else { 32u8 };
    let mut seen = [0u32; 2];
    for i in 0..34u16 {
        if !read(FLAT_OFF + i * 5, &mut buf[..5]) { return None; }
        if i >= u16::from(count) {
            if buf[..5].iter().any(|&b| b != 0) { return None; }
            continue;
        }
        let (width, height) = widget_size(buf[0], buf[3])?;
        if (buf[3] == 2 && has_font == 0) || buf[0] >= count || buf[4] > 1 { return None; }
        let bank = usize::from(buf[0] >> 5);
        let bit = 1u32 << (buf[0] & 31);
        if seen[bank] & bit != 0 || u16::from(buf[1]) + width > 128 || u16::from(buf[2]) + height > 64 {
            return None;
        }
        seen[bank] |= bit;
    }

    for i in 0..u16::from(ext_ops) {
        if !read(EXT_OFF + i * 6, &mut buf[..6]) { return None; }
        if !(1..=4).contains(&buf[0]) || buf[3] == 0 || buf[4] == 0
            || u16::from(buf[1]) + u16::from(buf[3]) > 128
            || u16::from(buf[2]) + u16::from(buf[4]) > 64
        {
            return None;
        }
    }

    Some(Theme {
        flags,
        font,
        inset,
        meter,
        splash,
        has_battery: has_battery != 0,
        has_font: has_font != 0,
        separate_names: separate_names != 0,
        name_len,
        ext_ops,
        marker,
    })
}

// Geometry validation; Catalog/compiler supplies final positions.
#[inline(never)]
pub fn widget_size(source: u8, font: u8) -> Option<(u16, u16)> {
    if font > 0 {
        return if matches!(source, 8 | 13) {
            match font { 1 => Some((54, 10)), 2 => Some((72, 12)), _ => None }
        } else {
            None
        };
    }
    Some(match source {
        0 | 7 | 12 => (30, 8),
        1 | 6 | 11 | 29 | 30 | 31 => (10, 8),
        2 => (17, 8),
        3 => (60, 8),
        4 => (65, 8),
        5 | 10 => (7, 8),
        8 | 13 => (82, 17),
        9 | 14 => (12, 6),
        15 | 22 | 18 | 25 => (16, 6),
        16 | 23 => (24, 6),
        17 | 24 | 19 | 26 => (4, 6),
        20 | 27 => (20, 6),
        21 | 28 => (32, 6),
        32 | 33 => (60, 8),
        _ => return None,
    })
}
