#!/usr/bin/env python3
"""Correct API27 cable capability ceiling in an isolated experimental Aura copy.

The original resident probe was built with the API25 cable record. Adding
Rust API27 and rebuilding the C library alone does not update that byte.
Without this offline-only patch, a device advertises API25 but accepts API27
modules. Production builds should use the normal apply-capability-query.py
with matching K6_PACKET_MAILBOX=1 gates instead.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re

MARKER="// FLUX_CAP_RECORD_BEGIN"
RECORD=re.compile(r"(let mut d = \[b'K', b'6', b'C', b'P', 2, \d+, )(\d+)(, 0,)")


def apply(work: Path) -> None:
    work=work.resolve()
    if not work.name.startswith("aura-shared-stack-api27-copy-"):
        raise ValueError("must use an isolated aura-shared-stack-api27-copy-*")
    pager=work/"src/app/pager.rs"
    cps=work/"src/cps/mod.rs"
    if not pager.is_file() or not cps.is_file():
        raise ValueError("missing isolated generated source tree")
    if 'if cfg!(k6_packet_mailbox) { 27 }' not in pager.read_text():
        raise ValueError("Rust pager must declare API27 first")
    text=cps.read_text()
    if text.count(MARKER)!=1 or text.count("// FLUX_CAP_RECORD_END")!=1:
        raise ValueError("missing unique versioned capability record")
    matches=list(RECORD.finditer(text))
    if len(matches)!=1:
        raise ValueError("missing unique K6CP capability-byte declaration")
    m=matches[0]
    level=int(m.group(2))
    if level not in (25,26,27):
        raise ValueError(f"refusing to rewrite unrelated API level {level}")
    if level==27:return
    updated=text[:m.start(2)]+"27"+text[m.end(2):]
    cps.write_text(updated)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("copy",type=Path)
    apply(p.parse_args().copy)
    print("Experimental K6CP ceiling checked: API27")
