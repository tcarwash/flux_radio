#!/usr/bin/env python3
"""Install bounded serial Inbox diagnostic in a generated, opt-in K6 host.

Called only by build-fd6818b.sh with K6_NATIVE_INBOX=1,
K6_INBOX_SERIAL_TEST=1, live serial and remote UI enabled. Never touches
a radio or a normal production image.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

CONST = '''// Boot-local Inbox diagnostic: four fixed non-system messages only.
#[cfg(k6_inbox_serial_test)]
const INBOX_TEST:u8=0x87;
'''

ARM = '''        // No payload or caller-provided text: fixed, untrusted test notices.
        #[cfg(k6_inbox_serial_test)]
        INBOX_TEST if (1..=4).contains(&req.arg) => {
            if !idle || app.power_save_is_asleep() {
                reply(req,&[BUSY]);
                return;
            }
            unsafe extern "C" {
                fn k6_inbox_test_publish(which:u32)->i32;
            }
            let rc=unsafe{k6_inbox_test_publish(req.arg)};
            reply(req,&[OK,if rc==0 {0} else if rc==1 {1} else {2}]);
        }
'''

def exactly_once(text: str, old: str, new: str) -> str:
    if new in text:
        if text.count(new) != 1:
            raise ValueError("Duplicate Inbox diagnostic patch")
        return text
    if text.count(old) != 1:
        raise ValueError(f"Missing/ambiguous serial command patch point: {old[:70]}")
    return text.replace(old, new + old, 1)


def apply(work: Path):
    if work.name != "aura-fd6818b-port" or work.parent.name != "build":
        raise ValueError("Only the generated Aura builder checkout may be patched")
    work = work.resolve()
    live = work / "src/cps/live.rs"
    app = work / "src/app/mod.rs"
    archive = work / "lib/libsotto_k6.a"
    if not live.is_file() or not app.is_file() or not archive.is_file():
        raise ValueError("Missing generated serial host / module archive")
    if 'k6_inbox_status()' not in (work / 'src/ui/native_inbox.rs').read_text():
        raise ValueError("Native Inbox absent; refusing serial diagnostic")
    if "pub fn live_virtual_key(" not in app.read_text():
        raise ValueError("Remote UI must be enabled for Inbox diagnostic")
    current = live.read_text()
    current = exactly_once(current,
        '// Boot-local diagnostic mailbox, populated only by module say("MAB1:...").\n',
        CONST)
    current = exactly_once(current,
        '        MODE => {',
        ARM)
    # Modify the generated host only; normal Flux source never changes.
    live.write_text(current)
    # The publisher must already be compiled into the native resident TU.
    # A separate C object would duplicate k6sn_publish and waste flash.
    symbols = subprocess.check_output(
        ["llvm-nm", "-g", str(archive)], text=True)
    if symbols.count(" T k6_inbox_test_publish") != 1:
        raise ValueError("Missing/duplicate resident test publisher")
    print("Installed opt-in serial Inbox diagnostic (four fixed messages; no RF/SPI)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-inbox-serial-test.py GENERATED_AURA_DIR")
    apply(Path(sys.argv[1]))
