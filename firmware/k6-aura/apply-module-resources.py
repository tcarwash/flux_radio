#!/usr/bin/env python3
"""Fail-closed per-run K6RS trailer checks in generated Aura module launcher.

No table ABI change, no SPI writes or persistent RAM. Recognizes trailing
K6AUTO1 identity marker and the signed K6RS trailer immediately before it.
Idempotent on the persisted/generated Aura checkout.
"""
from pathlib import Path

p=Path(__file__).resolve().parent/"build/aura-fd6818b-port/src/app/pager.rs"
s=p.read_text()
marker="// K6RS_RUNTIME_BEGIN"
if marker not in s:
    anchor='    #[cfg(feature = "blowfang-host")]\n    if module_stack_bytes() < 768 {'
    if s.count(anchor)!=1:
        # Compact host trims the older stack check before this overlay runs.
        # MOD_CTX has already been initialized at this diagnostic anchor.
        anchor='    rl!(\n        "K6 MOD run serial={}'
    if s.count(anchor)!=1:
        raise SystemExit("K6RS: cannot locate unique module preflight anchor")
    s=s.replace(anchor,
'''    // A signed K6RS declaration is mandatory for the declared sizes.
    // Reject impossible modules before any user code, RF or SPI operation.
    if !k6rs_allow_run(code_len, scratch_end().saturating_sub(scratch)) {
        rl!("K6 MOD refused: signed resource requirements exceed host capacity");
        unsafe {
            (*addr_of_mut!(MOD_CTX)).app = core::ptr::null_mut();
            ffi::km_reset();
        }
        return;
    }
'''+anchor,1)
    s+='''
// K6RS_RUNTIME_BEGIN
// This is inside the signed K6M code payload, not arbitrary manifest text.
// A marker after K6RS is possible only for slot-independent auto modules.
fn k6rs_allow_run(code_len: usize, scratch: usize) -> bool {
    let code = unsafe { arena::base().add(16) };
    let auto = code_len >= 24
        && unsafe {core::slice::from_raw_parts(code.add(code_len-24),8)} == b"K6AUTO1\0";
    let suffix = if auto {24} else {0};
    if code_len < suffix + 16 {return true;}
    let d = unsafe {code.add(code_len-suffix-16)};
    if unsafe {core::slice::from_raw_parts(d,4)} != b"K6RS" {return true;}
    if unsafe {*d.add(4)!=1 || *d.add(5)!=0} {return false;}
    for i in 10..16 {
        if unsafe {*d.add(i)} != 0 {return false;}
    }
    let ram = (unsafe {*d.add(6)} as usize) | ((unsafe {*d.add(7)} as usize) << 8);
    let spi = (unsafe {*d.add(8)} as usize) | ((unsafe {*d.add(9)} as usize) << 8);
    ram <= scratch && (spi == 0 || (spi <= 4080 && cfg!(k6_spi_workspace) && MOD_API.level >= 32))
}
// K6RS_RUNTIME_END
'''
    p.write_text(s)
print("Applied signed module scratch preflight")
