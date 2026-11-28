#!/usr/bin/env python3
"""Offline-only read-only factory VFO unread marker; never flash this probe."""
from pathlib import Path
import argparse
import subprocess

ROOT=Path(__file__).resolve().parents[1]
ANCHOR="    draw_status_bar(lcd, app);\n"
MARKER="    // K6_SHARED_VFO_BADGE_BEGIN"
BADGE="""    // K6_SHARED_VFO_BADGE_BEGIN
    // Factory VFO reserves x=74 between the DW and VX indicators.
    // The C resident object is read only; no acknowledgement or auto-TX.
    #[cfg(k6_shared_vfo_badge)]
    if unsafe {
        extern "C" { fn k6_shared_vfo_unread() -> u32; }
        k6_shared_vfo_unread() != 0
    } {
        Text::new("!", Point::new(74, FONT_5X8.baseline as i32),
                  MonoTextStyle::new(&FONT_5X8, BinaryColor::On))
            .draw(lcd).ok();
    }
    // K6_SHARED_VFO_BADGE_END
"""

def apply(work:Path):
    work=work.resolve()
    if not work.name.startswith("aura-shared-vfo-badge-copy-"):
        raise ValueError("use isolated aura-shared-vfo-badge-copy-* only")
    p=work/"src/ui/standby.rs"
    pager=work/"src/app/pager.rs"
    main=work/"src/main.rs"
    archive=work/"lib/libsotto_k6.a"
    if not all(x.is_file() for x in (p,pager,main,archive)):
        raise ValueError("missing copied C/Rust service tree")
    if '#[link_name = "K6_SHARED_RESIDENT"]' not in pager.read_text():
        raise ValueError("C-owned API27 packet mailbox not linked")
    if "k6_shared_probe_init" not in main.read_text():
        raise ValueError("C resident initializer absent")
    code=p.read_text()
    if MARKER in code or code.count(ANCHOR)!=1:
        raise ValueError("badge already applied or VFO anchor changed")
    members=subprocess.check_output(["llvm-ar","t",str(archive)],text=True).splitlines()
    if members.count("k6_shared_resident_probe.o")!=1:
        raise ValueError("expected one resident object")
    obj=work/"lib/k6_shared_vfo_readout.o"
    subprocess.run(["clang","--target=thumbv6m-none-eabi","-mcpu=cortex-m0",
                    "-mthumb","-Oz","-ffreestanding","-fno-builtin",
                    "-ffunction-sections","-fdata-sections",
                    "-I",str(ROOT/"c/k6/mod"),"-c",
                    str(ROOT/"c/k6/mod/k6_shared_vfo_readout.c"),
                    "-o",str(obj)],check=True)
    subprocess.run(["llvm-ar","r",str(archive),str(obj)],check=True)
    subprocess.run(["llvm-ar","s",str(archive)],check=True)
    p.write_text(code.replace(ANCHOR,ANCHOR+BADGE,1))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy",type=Path)
    apply(parser.parse_args().copy)
