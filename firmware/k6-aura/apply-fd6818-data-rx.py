#!/usr/bin/env python3
"""Wire original FD6818 RX-only raw FSK host methods to the real 0x4819 driver.

No TX method and no Card Link module storage API are enabled here. The
shared module ABI stays at level 23; configured FSK API 24 remains gated.
This patch only changes generated Aura host sources, not the FD6818B branch.
"""
from pathlib import Path
import re

root=Path(__file__).parent/'build/aura-fd6818b-port'
p=root/'src/app/pager.rs'
s=p.read_text()
for function in ('mod_fsk_rx_start','mod_fsk_rx_ready','mod_fsk_rx_read','mod_fsk_rx_stop'):
    match=re.search(r'unsafe extern "C" fn '+function+r'\([^\n]*\)\s*(?:->\s*\w+\s*)?\{',s)
    if not match: raise SystemExit(f'{function}: missing FSK host callback')
    start=match.end()
    end=s.index('\n}',start)
    body=s[start:end]
    old_yes='#[cfg(feature = "fd6818b")]'
    old_no='#[cfg(not(feature = "fd6818b"))]'
    yes='#[cfg(any(feature = "fd6818b", k6_fd6818_data_rx))]'
    no='#[cfg(not(any(feature = "fd6818b", k6_fd6818_data_rx)))]'
    if yes not in body:
        expected_no = 0 if function == 'mod_fsk_rx_stop' else 1
        if body.count(old_yes)!=1 or body.count(old_no)!=expected_no:
            raise SystemExit(f'{function}: unexpected chipset gate count; fail closed')
        body=body.replace(old_yes,yes).replace(old_no,no)
        s=s[:start]+body+s[end:]
# Keep the real Card Link store unavailable while only RX hardware is tested.
old_card='#[cfg(all(feature = "spilib", not(k6_no_fsk_rx)))]\nunsafe extern "C" fn mod_card_store('
new_card='#[cfg(all(feature = "spilib", not(k6_no_fsk_rx), not(k6_fd6818_data_rx)))]\nunsafe extern "C" fn mod_card_store('
old_stub='#[cfg(all(feature = "spilib", k6_no_fsk_rx))]\nunsafe extern "C" fn mod_card_store('
new_stub='#[cfg(all(feature = "spilib", any(k6_no_fsk_rx, k6_fd6818_data_rx)))]\nunsafe extern "C" fn mod_card_store('
if new_card not in s:
    if s.count(old_card)!=1 or s.count(old_stub)!=1:
        raise SystemExit('unexpected Card Link store gate; fail closed')
    s=s.replace(old_card,new_card,1).replace(old_stub,new_stub,1)
p.write_text(s)
p=root/'build.rs'
s=p.read_text()
marker='cargo:rustc-check-cfg=cfg(k6_fd6818_data_rx)'
if marker not in s:
    if s.count('fn main() {')!=1:raise SystemExit('unexpected build.rs main anchor')
    s=s.replace('fn main() {','fn main() {\n    println!("'+marker+'");',1)
    p.write_text(s)
print('Original-FD6818 raw FSK RX gate available; TX and Card Link storage remain unavailable')
