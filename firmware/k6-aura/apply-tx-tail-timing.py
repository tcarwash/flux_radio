#!/usr/bin/env python3
"""Set experimental low-latency voice tail and CW break-in hangs on pinned Aura.

The settings are compiled in, not persisted to SPI. Defaults for this
research branch: voice 60ms, CW Full 60ms, CW Semi 300ms. The ordinary
CW carrier-key-off is NOT delayed by these hang values. A different
instrumented build can pass K6_FM_TAIL_MS, K6_CW_FULL_HANG_MS and
K6_CW_SEMI_HANG_MS without editing sources. A non-10ms multiple is
refused because CW hang is counted in 10ms ticks.
"""
import os
from pathlib import Path
import re


def milliseconds(name, default, minimum, maximum, granularity):
    txt=os.getenv(name,str(default))
    if not txt.isascii() or not txt.isdecimal():
        raise ValueError(f"{name} must be a decimal integer, got {txt!r}")
    val=int(txt)
    if not minimum <= val <= maximum or val % granularity:
        raise ValueError(f"{name} must be {minimum}..{maximum} ms in {granularity}-ms steps")
    return val


def replace_constant(path, name, ms, *, cw=False):
    pattern=rf"(?m)^(const {re.escape(name)}: u(?:16|32) = )([0-9_]+)(;.*)$"
    original=path.read_text()
    matches=list(re.finditer(pattern,original))
    if len(matches)!=1:
        raise RuntimeError(f"expected exactly one {name} in {path}, saw {len(matches)}")
    replacement=ms//10 if cw else ms
    updated=re.sub(pattern,lambda m:m.group(1)+str(replacement)+m.group(3),original)
    if updated!=original:
        path.write_text(updated)


def apply(source, *,fm_tail=60,cw_full=60,cw_semi=300):
    source=Path(source)
    for name,val,low,high,step in (
            ("K6_FM_TAIL_MS",fm_tail,0,300,10),
            ("K6_CW_FULL_HANG_MS",cw_full,0,300,10),
            ("K6_CW_SEMI_HANG_MS",cw_semi,0,1200,10)):
        if not low<=val<=high or val%step:
            raise ValueError(f"{name} invalid")
    radio=source/"device/radio.rs"
    app=source/"app/mod.rs"
    replace_constant(radio,"SEND_TAIL_HOLD_MS",fm_tail)
    replace_constant(app,"CW_FULL_HANG_TICKS",cw_full,cw=True)
    replace_constant(app,"CW_SEMI_HANG_TICKS",cw_semi,cw=True)
    print(f"TX-tail bench: FM={fm_tail} ms, CW Full={cw_full} ms, CW Semi={cw_semi} ms")


def main():
    root=Path(os.getenv("K6_AURA_SRC",Path(__file__).parent/"build/aura-fd6818b-port/src"))
    apply(root,
          fm_tail=milliseconds("K6_FM_TAIL_MS",60,0,300,10),
          cw_full=milliseconds("K6_CW_FULL_HANG_MS",60,0,300,10),
          cw_semi=milliseconds("K6_CW_SEMI_HANG_MS",300,0,1200,10))


if __name__=="__main__":
    main()
