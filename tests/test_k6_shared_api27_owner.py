"""Offline ABI and ownership proof for the opt-in C/Rust API27 resident bus.

No device, SPI, TX or pack-build access. The default API27 variant continues
to own a Rust static; k6_shared_resident instead uses the packet prefix of the
real C shared service. Test real native executable linkage and Thumbv6-M symbols.
"""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "firmware/k6-aura/apply-packet-mailbox.py"
C_OWNER = ROOT / "c/k6/mod/k6_shared_resident_probe.c"


def rust_body() -> str:
    source = OVERLAY.read_text()
    return source.split("impl_block = '''", 1)[1].split("'''", 1)[0]


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=60)


def test_c_packet_offset_and_thumb_layout(tmp_path):
    if not shutil.which("clang"):
        pytest.skip("Clang not installed")
    src = tmp_path / "abi.c"
    src.write_text('''#include "k6_shared_services.h"
#include <stddef.h>
_Static_assert(offsetof(k6ss_bus_t, packets) == 0, "must be first");
_Static_assert(sizeof(k6mb_bus_t) == 708, "C API27 mailbox changed");
_Static_assert(sizeof(k6ss_bus_t) == 976, "C resident object changed");
_Static_assert(offsetof(k6ss_bus_t, notifications) == 708, "shelf overlap");
_Static_assert(offsetof(k6ss_bus_t, standby) == 948, "policy overlap");
int main(void) { return 0; }
''')
    run("clang", "--target=thumbv6m-none-eabi", "-mcpu=cortex-m0",
        "-mthumb", "-ffreestanding", "-std=c11", "-Wall", "-Werror",
        "-I", str(ROOT/"c/k6/mod"), "-c", str(src), "-o", str(tmp_path/"abi.o"))


def test_shared_symbol_only_and_no_rust_duplicate(tmp_path):
    if not shutil.which("rustc") or not shutil.which("cc"):
        pytest.skip("Rust and C native compilers required")
    c_obj = tmp_path / "owner.o"
    run("cc", "-O2", "-Wall", "-Wextra", "-Werror",
        "-c", str(C_OWNER), "-o", str(c_obj))
    code = rust_body() + """
extern "C" {
    fn k6_shared_probe_init() -> i32;
    fn k6_shared_probe_battery(bars: u32) -> i32;
    #[link_name = "K6_SHARED_RESIDENT"]
    static SHARED_BYTES: [u8; 976];
}
fn main() {
    assert_eq!(core::mem::size_of::<K6MbBus>(), 708);
    assert_eq!(core::mem::size_of::<K6MbTxSlot>(), 156);
    assert_eq!(core::mem::size_of::<K6MbRxFrame>(), 136);
    assert_eq!(unsafe { k6_shared_probe_init() }, 0);
    let p = core::ptr::addr_of_mut!(K6MB_BUS);
    assert_eq!(p as usize, core::ptr::addr_of!(SHARED_BYTES) as usize);
    assert_eq!(unsafe { (*p).tx.version }, 1);
    assert_eq!(unsafe { (*p).tnc_phase }, false);
    unsafe { (*p).tnc_phase = true };
    assert_eq!(unsafe { SHARED_BYTES[0] }, 1);
    assert_eq!(unsafe { k6_shared_probe_battery(0) }, 0);
    assert_eq!(unsafe { k6_shared_probe_battery(0) }, 0);
    assert_eq!(unsafe { k6_shared_probe_battery(0) }, 1);
    // C notice publication cannot reset or overwrite the Rust API27 bus.
    assert_eq!(unsafe { (*p).tnc_phase }, true);
    assert_eq!(unsafe { (*p).tx.version }, 1);
    assert_eq!(unsafe { SHARED_BYTES[720] }, 1);
    let text = unsafe { core::slice::from_raw_parts(SHARED_BYTES.as_ptr().add(754), 11) };
    assert_eq!(text, b"LOW BATTERY");
}
"""
    src = tmp_path / "probe.rs"
    src.write_text(code)
    exe = tmp_path / "probe"
    run("rustc", "--edition=2021", "--cfg", "k6_packet_mailbox",
        "--cfg", "k6_shared_resident", "-Awarnings", str(src),
        "-C", f"link-arg={c_obj}", "-o", str(exe))
    run(str(exe))

    # The legacy cfg still compiles without the C owner.
    run("rustc", "--edition=2021", "--crate-type=lib", "--cfg",
        "k6_packet_mailbox", "-Awarnings",
        str(_legacy_fixture(tmp_path, rust_body())), "-o",
        str(tmp_path/"legacy.rlib"))


def _legacy_fixture(tmp_path, body):
    src = tmp_path / "legacy.rs"
    src.write_text(body + "\nfn legacy_test() { let _ = core::ptr::addr_of!(K6MB_BUS); }\n")
    return src


def test_shared_feature_requires_actual_c_owner(tmp_path):
    if not shutil.which("rustc"):
        pytest.skip("Rust compiler required")
    body = rust_body()
    src = tmp_path/"bad.rs"
    src.write_text(body + """
fn main() {
    let p = core::ptr::addr_of!(K6MB_BUS);
    // Make the dependency reachable so the linker cannot discard it.
    println!("{:p}", p);
}
""")
    exe = tmp_path/"bad"
    cmd = ["rustc", "--edition=2021", "-Awarnings",
           "--cfg", "k6_packet_mailbox", "--cfg", "k6_shared_resident",
           str(src), "-o", str(exe)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert p.returncode != 0, "shared cfg linked without the C owner"
    assert "K6_SHARED_RESIDENT" in p.stderr
