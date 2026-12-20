#!/usr/bin/env python3
"""Recover MCU flash in the generated Aura tree without changing behavior.

Every edit is an exact old/new pair, so --restore puts back the text the
earlier source-anchor overlays expect when a generated checkout is reused.

- Settings and the two VFO sides are built by out-of-line helpers at boot.
  Inlined, LLVM chose between the stored and default settings per field.
- CPS and live replies are sent as they are built (frame::send) instead of
  being encoded into a buffer first. The bytes on the wire are the same.
- The normal and running-module screenshots share one page sender.
- Serial trace lines that no tool, test or document reads are dropped, and
  long refusal texts are shortened. Lines that host tools parse are kept.
- Two channel-name cuts use str::get, which also cannot panic on a name
  whose cut would fall inside a multi-byte character.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent

SIDE = '''            side::Side {
                vfo_chan: ChVfoMode::Vfo,
                channel_num: 0,
                freq_step: DEFAULT_STEP_INDEX,
                rx_freq_hz: default_cfg.freq_hz,
                tx_freq_hz: default_cfg.tx_freq_hz,
                freq_dir: 0,
                offset_hz: 0,
                reversed: false,
                ani_target: None,
                cfg: default_cfg,
                name: [0; 12],
                vfo_backup: side::VfoBackup {
                    rx_freq_hz: default_cfg.freq_hz,
                    freq_dir: 0,
                    offset_hz: 0,
                    wide_band: default_cfg.wide_band,
                    power: default_cfg.power,
                    subaudio_tx: default_cfg.subaudio_tx,
                    subaudio_rx: default_cfg.subaudio_rx,
                    ani_target: None,
                },
            },
'''
BOOT_SIDE = '''impl Side {
    /// A side before its saved VFO or channel is loaded.
    #[inline(never)]
    pub fn boot(cfg: &ChannelConfig) -> Side {
        let cfg = *cfg;
        Side {
            vfo_chan: ChVfoMode::Vfo,
            channel_num: 0,
            freq_step: super::DEFAULT_STEP_INDEX,
            rx_freq_hz: cfg.freq_hz,
            tx_freq_hz: cfg.tx_freq_hz,
            freq_dir: 0,
            offset_hz: 0,
            reversed: false,
            ani_target: None,
            cfg,
            name: [0; 12],
            vfo_backup: VfoBackup {
                rx_freq_hz: cfg.freq_hz,
                freq_dir: 0,
                offset_hz: 0,
                wide_band: cfg.wide_band,
                power: cfg.power,
                subaudio_tx: cfg.subaudio_tx,
                subaudio_rx: cfg.subaudio_rx,
                ani_target: None,
            },
        }
    }

    pub fn refresh_cfg_freqs(&mut self) {
'''
BOOT = [
    ("app/mod.rs", "        let mut sides = [\n" + SIDE + SIDE + "        ];\n",
     "        let mut sides = [side::Side::boot(&default_cfg), side::Side::boot(&default_cfg)];\n"),
    ("app/side.rs", "impl Side {\n    pub fn refresh_cfg_freqs(&mut self) {\n", BOOT_SIDE),
    ("app/mod.rs", '''        let settings = storage
            .load_settings()
            .unwrap_or(flash_map::Settings::DEFAULT);
''', "        let settings = storage.settings_or_default();\n"),
    ("device/storage.rs", '''    pub fn save_settings(&mut self, settings: &flash_map::Settings) {
''', '''    #[inline(never)]
    pub fn settings_or_default(&mut self) -> flash_map::Settings {
        match self.load_settings() {
            Some(s) => s,
            None => flash_map::Settings::DEFAULT,
        }
    }

    pub(crate) fn save_settings(&mut self, settings: &flash_map::Settings) {
'''),
    ("ui/standby.rs", "&name[..name.len().min(12)]", "name.get(..12).unwrap_or(name)"),
    ("ui/standby.rs", "&name[..name.len().min(9)]", "name.get(..9).unwrap_or(name)"),
]

TABLE = '''    const TABLE: [u16; 16] = [
        0x0000,0x1021,0x2042,0x3063,0x4084,0x50a5,0x60c6,0x70e7,
        0x8108,0x9129,0xa14a,0xb16b,0xc18c,0xd1ad,0xe1ce,0xf1ef,
    ];
'''
CFG = "#[cfg(any(k6_serial_lab, k6_serial_transport))]\n"
CRC_OLD = "pub(crate) fn crc16_xmodem(data: &[u8]) -> u16 {\n" + TABLE + "    let mut crc = 0u16;\n"
CRC_NEW = ("pub(crate) fn crc16_xmodem(data: &[u8]) -> u16 { crc16_xmodem_from(0, data) }\n\n"
           "/// Continue a CRC-16/XMODEM over more data.\n" + CFG + "#[inline(never)]\n"
           "pub(crate) fn crc16_xmodem_from(mut crc: u16, data: &[u8]) -> u16 {\n" + TABLE)
SEND = '''/// Send a response frame on the UART as it is built: the bytes `encode`
/// gives, with no frame buffer.
#[inline(never)]
pub fn send(cmd: u8, addr: u16, data: &[u8]) {
    let a = addr.to_be_bytes();
    let n = (data.len() as u16).to_be_bytes();
    let head = [HEADER, cmd, a[0], a[1], n[0], n[1]];
    let crc = crc16_xmodem_from(crc16_xmodem(&head[1..]), data);
    send_all(&head);
    send_all(data);
    send_all(&crc.to_be_bytes());
}

#[inline(never)]
fn send_all(bytes: &[u8]) {
    for &b in bytes {
        crate::hal::uart::send_byte(b);
    }
}

'''
ENCODE = "/// Encode a response frame into `out`, returning the number of bytes\n"
PAGE_ARGS = "((req.seq as u16)<<8)|(chunk as u16)"
FRAMES = [
    ("hal/wear_leveled.rs", CRC_OLD, CRC_NEW),
    ("cps/frame.rs", "use crate::hal::wear_leveled::crc16_xmodem;\n",
     "use crate::hal::wear_leveled::{crc16_xmodem, crc16_xmodem_from};\n"),
    ("cps/frame.rs", ENCODE, SEND + "#[allow(dead_code)]\n/// Encode a response frame into `out`, and return the number of bytes\n"),
    ("cps/frame.rs", '''    let mut buf = [0u8; 5 + MAX_DATA];
    buf[0] = cmd;
    buf[1..3].copy_from_slice(&addr.to_be_bytes());
    buf[3..5].copy_from_slice(&(data.len() as u16).to_be_bytes());
    buf[5..5 + data.len()].copy_from_slice(data);
    crc16_xmodem(&buf[..5 + data.len()])
''', '''    let a = addr.to_be_bytes();
    let n = (data.len() as u16).to_be_bytes();
    crc16_xmodem_from(crc16_xmodem(&[cmd, a[0], a[1], n[0], n[1]]), data)
'''),
    ("cps/mod.rs", '''fn send_response(dbg: &mut DebugUart, cmd: u8, addr: u16, data: &[u8]) {
    let mut out = [0u8; 8 + frame::MAX_DATA];
    let n = frame::encode(&mut out, cmd, addr, data);
    dbg.write_bytes(&out[..n]);
''', '''fn send_response(_dbg: &mut DebugUart, cmd: u8, addr: u16, data: &[u8]) {
    frame::send(cmd, addr, data);
'''),
    ("cps/live.rs", '''    let mut buf = [0u8; 73];
    let n = frame::encode(&mut buf, req.cmd, req.seq as u16, data);
    for &b in &buf[..n] { uart::send_byte(b); }
''', "    frame::send(req.cmd, req.seq as u16, data);\n"),
    ("cps/live.rs", '''        let mut buf=[0u8;268];
        let n=frame::encode(&mut buf,BURST_DATA,req.seq as u16,&data);
        for &b in &buf[..n] {uart::send_byte(b);}
''', "        frame::send(BURST_DATA,req.seq as u16,&data);\n"),
    ("cps/live.rs", '''    let mut buf=[0u8;V2_MAX+9];
    let mut data=[0u8;V2_MAX+1];
    data[1..1+payload.len()].copy_from_slice(payload);
    let n=frame::encode(&mut buf,req.cmd,req.seq as u16,&data[..1+payload.len()]);
    for &b in &buf[..n] {uart::send_byte(b);}
''', '''    let mut data=[0u8;V2_MAX+1];
    data[1..1+payload.len()].copy_from_slice(payload);
    frame::send(req.cmd,req.seq as u16,&data[..1+payload.len()]);
'''),
]

START = '''    reply(req,&[OK,b'F',b'L',b'S',b'C',1,128,64,8,64]);
    uart::flush();
    uart::set_binary_mode(true);
'''
END = '''    uart::flush();
    uart::set_binary_mode(false);
    reply(&Request{cmd:SCREEN_END,seq:req.seq,arg:0},&[OK,16]);
}
'''
SHARED = '''
// The screenshot wire format, shared by the normal and running-module paths:
// a header reply, 16 chunks of 64 bytes, then SCREEN_END.
#[cfg(k6_remote_ui)]
#[inline(never)]
fn capture_begin(req:&Request) {
''' + START + '''}
#[cfg(k6_remote_ui)]
#[inline(never)]
fn capture_page(req:&Request,page:u8,pixels:&[u8;128]) {
    let (left,right)=pixels.split_at(64);
    let chunk=((req.seq as u16)<<8)|(page as u16*2);
    frame::send(SCREEN_PAGE,chunk,left);
    frame::send(SCREEN_PAGE,chunk|1,right);
}
#[cfg(k6_remote_ui)]
#[inline(never)]
fn capture_end(req:&Request) {
''' + END
BASE = "    let base=core::ptr::addr_of!(crate::MODULE_PAGE_BUFFER_STORAGE).cast::<u8>();\n"
SCREEN = [
    ("cps/live.rs", START + BASE + '''    for page in 0..8usize {
        for half in 0..2usize {
            let chunk=page*2+half;
            let pixels=unsafe {core::slice::from_raw_parts(base.add(page*140+12+half*64),64)};
            let mut packet=[0u8;72];
            let n=frame::encode(&mut packet,SCREEN_PAGE,
                ((req.seq as u16)<<8)|(chunk as u16),pixels);
            for &byte in &packet[..n] {uart::send_byte(byte);}
        }
    }
''' + END, "    capture_begin(req);\n" + BASE + '''    for page in 0..8u8 {
        capture_page(req,page,unsafe{&*base.add(page as usize*140+12).cast::<[u8;128]>()});
    }
    capture_end(req);
}
''' + SHARED),
]
# Only present with the running-module live service (apply-module-live.py).
MODULE_SCREEN = [
    ("cps/live.rs", START + '''    let mut pixels=[0u8;128];
    for page in 0..8u8 {
        pixels.fill(0);
        crate::ui::draw_running_module_page(&mut pixels,page);
        for half in 0..2usize {
            let chunk=page as usize*2+half;
            let mut packet=[0u8;72];
            let n=frame::encode(&mut packet,SCREEN_PAGE,
                ((req.seq as u16)<<8)|(chunk as u16),&pixels[half*64..half*64+64]);
            for &byte in &packet[..n] {uart::send_byte(byte);}
        }
    }
''' + END, '''    capture_begin(req);
    let mut pixels=[0u8;128];
    for page in 0..8u8 {
        pixels.fill(0);
        crate::ui::draw_running_module_page(&mut pixels,page);
        capture_page(req,page,&pixels);
    }
    capture_end(req);
}
'''),
]

# (indent, trace text) dropped: nothing in the repository reads these.
DROPPED = [
    ("        ", "K6 FSK start begin"), ("        ", "K6 FSK start done"),
    ("            ", "K6 LCD flush no hook"), ("        ", "K6 LCD flush no module context"),
    ("    ", "K6 MODE return=AURA"), ("        ", "K6 MENU open queued"), ("    ", "K6 MENU host"),
]
SHORTER = [
    ("K6 MOD refused: signed resource requirements exceed host capacity", "K6 MOD refused: resources"),
    ("K6 RAM stack ran out (free={} B): rebooting, no report, no key-up",
     "K6 RAM stack ran out (free={} B): rebooting"),
    ("K6 MB refused: TNC slot unverified, no dispatch", "K6 MB refused: TNC slot"),
    ("K6 MB refused: staged packet expired, no dispatch", "K6 MB refused: expired"),
    ("K6 MB refused: LOOPBACK-EMU not installed, no dispatch", "K6 MB refused: no provider"),
    ("K6 MB refused: provider auth failed r={}", "K6 MB refused: auth r={}"),
    ("K6 MB dispatch LOOPBACK-EMU slot={} gen={}", "K6 MB run slot={} gen={}"),
    ("K6 MB provider done; TNC NOT auto-resumed (UART continuity unverified)", "K6 MB done"),
]
LOGS = [("app/pager.rs", f'{i}rl!("{t}");\n', f"{i}// size-trim: no serial line for {t}\n")
        for i, t in DROPPED]
LOGS += [("app/pager.rs", f'rl!("{a}"', f'rl!("{b}"') for a, b in SHORTER]

REQUIRED = BOOT + FRAMES + SCREEN + MODULE_SCREEN + LOGS


def swap(src: Path, name: str, old: str, new: str, strict: bool) -> None:
    path = src / name
    if not path.exists():
        if strict:
            raise SystemExit(f"size trim: missing {name}")
        return
    # Bytes, not text mode: generated sources may carry odd control bytes.
    data = path.read_bytes()
    a, b = old.encode(), new.encode()
    if data.count(a) == 1 and data.count(b) == 0:
        path.write_bytes(data.replace(a, b, 1))
    elif strict and not (data.count(a) == 0 and data.count(b) == 1):
        raise SystemExit(f"size trim: anchor mismatch in {name}: {old.strip()[:80]!r}")


def main(argv: list[str]) -> None:
    src = Path(argv[argv.index("--root") + 1]) if "--root" in argv else \
        HERE / "build/aura-fd6818b-port/src"
    if "--restore" in argv:
        for name, old, new in reversed(REQUIRED):
            swap(src, name, new, old, strict=False)
        return
    for name, old, new in REQUIRED:
        swap(src, name, old, new, strict=True)
    print("Applied flash size trim")


if __name__ == "__main__":
    main(sys.argv[1:])
