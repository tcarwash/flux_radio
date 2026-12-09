#!/usr/bin/env python3
"""Reversible, opt-in M0 flash-size hint for the native Flux key dispatcher.

Adds four noinline boundaries only when explicitly requested. The default
path removes exactly this overlay if it was applied to a persistent generated
Aura checkout, keeping normal firmware byte-for-byte behavior unchanged.
No settings, keymaps, function implementations, or Designer code are removed.
"""
from pathlib import Path
import sys

MARK="#[inline(never)] // FLUX_INBOX_HEADROOM: keep key path out of caller"
ANCHORS=(
    "pub(super) fn dispatch(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
    "fn dispatch_standby(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
    "fn dispatch_app_menu(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
    "fn dispatch_settings(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
)

def apply(path:Path,enabled:bool)->None:
    path=path.resolve()
    if path.name!="keys.rs" or path.parent.name!="app" or path.parent.parent.name!="src":
        raise ValueError("must patch the generated Aura src/app/keys.rs only")
    s=path.read_text()
    if not enabled and MARK not in s:
        return  # Never modify normal builds that have not opted in.
    for anchor in ANCHORS:
        if s.count(anchor)!=1:
            raise ValueError(f"missing/duplicate key-dispatch anchor: {anchor}")
        old=MARK+"\n"+anchor
        if enabled:
            if old in s:continue
            # Do not rewrite a function that already has an unrelated
            # inline attribute; this adapter is not a code transformation.
            if "#[inline(" in s[max(0,s.index(anchor)-48):s.index(anchor)]:
                raise ValueError(f"conflicting inline attribute: {anchor}")
            s=s.replace(anchor,old,1)
        else:
            s=s.replace(old,anchor,1)
    path.write_text(s)

if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[2] not in ("0","1"):
        raise SystemExit("usage: apply-inbox-headroom.py /isolated/src/app/keys.rs 0|1")
    apply(Path(sys.argv[1]),sys.argv[2]=="1")
