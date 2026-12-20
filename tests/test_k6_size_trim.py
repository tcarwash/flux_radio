"""Flash size trim overlay: exact, reversible, and the same bytes on the cable."""
import importlib.util
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "firmware/k6-aura/apply-size-trim.py"
BUILD = (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()
spec = importlib.util.spec_from_file_location("apply_size_trim", SCRIPT)
trim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trim)


def tree(root):
    """A source tree holding each anchor once, as the generated checkout does."""
    for name in {name for name, _, _ in trim.REQUIRED}:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("// head\n" + "\n// --\n".join(
            old for n, old, _ in trim.REQUIRED if n == name) + "\n// tail\n")
    return {p: p.read_bytes() for p in root.rglob("*.rs")}


def test_apply_is_idempotent_and_restore_is_exact(tmp_path):
    before = tree(tmp_path)
    trim.main(["--root", str(tmp_path)])
    after = {p: p.read_bytes() for p in before}
    assert after != before
    trim.main(["--root", str(tmp_path)])
    assert {p: p.read_bytes() for p in before} == after
    trim.main(["--root", str(tmp_path), "--restore"])
    assert {p: p.read_bytes() for p in before} == before
    trim.main(["--root", str(tmp_path), "--restore"])
    assert {p: p.read_bytes() for p in before} == before


def test_unknown_source_is_refused(tmp_path):
    tree(tmp_path)
    (tmp_path / "app/pager.rs").write_text("fn changed_upstream() {}\n")
    with pytest.raises(SystemExit, match="anchor mismatch"):
        trim.main(["--root", str(tmp_path)])


def test_lines_host_tools_parse_are_kept():
    touched = " ".join(old for name, old, _ in trim.LOGS)
    for kept in ("K6 MOD say", "K6 MOD ret=", "K6 MOD run ", "K6 MOD tx ", "K6 LCD hook",
                 "K6 LIB run", "K6 LIB put", "K6 MENU open modules", "K6 MENU run row",
                 "K6 CABLE", "NOTIFY", "K6 PANIC"):
        assert kept not in touched


def test_build_runs_the_trim_after_the_other_text_overlays():
    assert "K6_SIZE_TRIM=${K6_SIZE_TRIM:-1}" in BUILD
    assert BUILD.count('python3 "$HERE/apply-size-trim.py"; fi') == 2
    for part in BUILD.split('python3 "$HERE/apply-size-trim.py"; fi')[:2]:
        assert part.rstrip().splitlines()[-1].strip().startswith(
            ('python3 "$HERE/apply-flash-dedup.py"', 'if [ "${K6_SIZE_TRIM:-0}" = 1 ]; then'))
    assert BUILD.index("apply-size-trim.py\" --restore") < BUILD.index("apply-ui-out.py\" --restore")


@pytest.mark.skipif(not shutil.which("rustc"), reason="rustc missing")
def test_streamed_frame_matches_encoded_frame(tmp_path):
    frame = "".join(new for name, _, new in trim.FRAMES if name == "cps/frame.rs" and "fn send(" in new)
    source = trim.CRC_NEW.replace(trim.CFG, "") + '''    for &byte in data {
        crc = (crc << 4) ^ TABLE[((crc >> 12) as u8 ^ (byte >> 4)) as usize];
        crc = (crc << 4) ^ TABLE[((crc >> 12) as u8 ^ (byte & 15)) as usize];
    }
    crc
}
mod hal { pub mod uart {
    pub static OUT: std::sync::Mutex<Vec<u8>> = std::sync::Mutex::new(Vec::new());
    pub fn send_byte(b: u8) { OUT.lock().unwrap().push(b); }
} }
const HEADER: u8 = 0xA6;
''' + frame + '''/// bytes
pub fn encode(out: &mut [u8], cmd: u8, addr: u16, data: &[u8]) -> usize {
    out[0] = HEADER; out[1] = cmd;
    out[2..4].copy_from_slice(&addr.to_be_bytes());
    out[4..6].copy_from_slice(&(data.len() as u16).to_be_bytes());
    out[6..6 + data.len()].copy_from_slice(data);
    let crc = crc16_xmodem(&out[1..6 + data.len()]);
    out[6 + data.len()..8 + data.len()].copy_from_slice(&crc.to_be_bytes());
    8 + data.len()
}
fn main() {
    assert_eq!(crc16_xmodem(b"123456789"), 0x31C3);
    let data: Vec<u8> = (0..260u32).map(|i| (i * 37 + 11) as u8).collect();
    for n in 0..=260 {
        let mut want = vec![0u8; 8 + n];
        assert_eq!(encode(&mut want, n as u8, (n * 251) as u16, &data[..n]), 8 + n);
        hal::uart::OUT.lock().unwrap().clear();
        send(n as u8, (n * 251) as u16, &data[..n]);
        assert_eq!(*hal::uart::OUT.lock().unwrap(), want);
    }
}
'''
    main = tmp_path / "frame.rs"
    main.write_text(source)
    subprocess.run(["rustc", "--edition", "2021", "-A", "warnings", "-o", str(tmp_path / "t"), str(main)],
                   check=True)
    subprocess.run([str(tmp_path / "t")], check=True)
