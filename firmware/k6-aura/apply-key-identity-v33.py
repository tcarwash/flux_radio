#!/usr/bin/env python3
"""Level 33 (append-only): key_identity() and a fixed table layout.

1. Pads levels 28-32 with unsupported stubs when no feature patch added them, so the
   table has the same layout as c/k6/k6_mod.h in every build (default build included).
2. Appends key_identity(): the v1 key id now held (or -1). Physical ids come from
   app.keypad.pressed_key; cable keys from the live key index. Both use the KeyId order
   (0-9, STAR, POUND, MENU, EXIT, UP, DOWN, VM, AB, BAND, SIDE1, SIDE2), the same as
   FLUX_KEY_* in c/common/flux_mod_v1.h.
3. Reports API level 33 (mailbox callbacks are present at every level >= 27 and refuse
   when not built).
Run after apply-flash-dedup.py. Idempotent: a second run changes nothing."""
import re, sys
from pathlib import Path

work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
# Live module ceiling: cps/mod.rs advertises module_api_max in the v2 MODULE_CAPS record
# (byte 6). The installer refuses modules above it, so level 33 must advertise 33.
cps = work / "src/cps/mod.rs"
cs = cps.read_text()
old_rec = "let mut d = [b'K', b'6', b'C', b'P', 2, 55, 27, 0,"
if "let mut d = [b'K', b'6', b'C', b'P', 2, 55, 33, 0," not in cs:
    assert cs.count(old_rec) == 1, "module_capability_record anchor not found"
    cs = cs.replace(old_rec, "let mut d = [b'K', b'6', b'C', b'P', 2, 55, 33, 0,")
    cps.write_text(cs)
    print("module_api_max advertised as 33")

p = work / "src/app/pager.rs"
s = p.read_bytes().decode("utf-8", errors="replace")
if "pub key_identity:" in s:
    print("key_identity already present; nothing to do")
    raise SystemExit(0)

lines = s.split("\n")

def find_one(pattern):
    hits = [i for i, l in enumerate(lines) if re.search(pattern, l)]
    if len(hits) != 1:
        raise SystemExit(f"apply-key-identity-v33: expected one match for {pattern!r}, got {len(hits)}")
    return hits[0]

PAD_FIELDS = [
    ("resource_open", "unsafe extern \"C\" fn(u32) -> i32", "pad_r_open"),
    ("resource_read", "unsafe extern \"C\" fn(u32, u32, *mut u8, u32) -> i32", "pad_r_read"),
    ("fsk_async", "unsafe extern \"C\" fn(u32, *const u16, u32) -> i32", "pad_fsk_async"),
    ("mic_stream", "unsafe extern \"C\" fn(u32, *mut u8, u32) -> i32", "pad_mic"),
    ("fsk4800_rx", "unsafe extern \"C\" fn(u32, *mut u16, u32) -> i32", "pad_fsk4800"),
    ("workspace_open", "unsafe extern \"C\" fn(u32) -> i32", "pad_ws_open"),
    ("workspace_read", "unsafe extern \"C\" fn(u32, *mut u8, u32) -> i32", "pad_ws_read"),
    ("workspace_write", "unsafe extern \"C\" fn(u32, *const u8, u32) -> i32", "pad_ws_write"),
    ("workspace_close", "unsafe extern \"C\" fn()", "pad_ws_close"),
]
has_tail = any(re.search(rf"pub {n}:", s) for n, _, _ in PAD_FIELDS)
pad_needed = not has_tail

# One shared unsupported stub (returns -1); each pad slot is that address cast to its
# own signature. Keeps flash cost low: the 4-pack build has ~0.5 KiB of native Inbox margin.
STUB = 'unsafe extern "C" fn mod_pad_unsupported() -> i32 { -1 }\n'

KEYID = '''/// key_identity (API level 33): the v1 id of the key held now, or -1. Physical keys come
/// from the keypad; cable (virtual) keys from the live index. Both use the KeyId order
/// (0-9, STAR, POUND, MENU, EXIT, UP, DOWN, VM, AB, BAND, SIDE1, SIDE2).
unsafe extern "C" fn mod_key_identity() -> i32 {
    if unsafe { mod_power_off_requested() } { return -1; }
    #[cfg(all(k6_remote_ui, k6_live_serial, feature = "spilib"))]
    if let Some(k) = mod_live_key() { return k as i32; }
    mod_tx_guard();
    let (app, syst) = unsafe { mod_ctx() };
    let pressed = app.keypad.pressed_key(syst);
    if matches!(pressed, Some(KeyId::Vm | KeyId::Ab)) {
        unsafe { core::ptr::write_volatile(core::ptr::addr_of_mut!(MOD_EXIT_TO_AURA), true) };
    }
    match pressed { Some(k) => k as i32, None => -1 }
}
'''

# 1. stubs + key_identity before mod_key_down
i_down = find_one(r'^unsafe extern "C" fn mod_key_down\(\) -> i32 \{')
block = []
if pad_needed:
    block += [STUB]
block += [KEYID]
lines[i_down:i_down] = "\n".join(block).split("\n")

# 2. struct: pad fields (if needed) then key_identity, before the struct's closing brace
i_pub = find_one(r"^\s+pub publish_rx: ")
j = i_pub + 1
while not re.match(r"^    \}$", lines[j]):
    j += 1
fields = []
if pad_needed:
    fields += [f"        pub {n}: {sig}," for n, sig, _ in PAD_FIELDS]
fields += ['        // level 33: the held key as its v1 id, or -1', '        pub key_identity: unsafe extern "C" fn() -> i32,']
lines[j:j] = fields

# 3. initializer: after the publish_rx entry
i_init = find_one(r"^    publish_rx: ")
init = []
if pad_needed:
    init += [f'    {n}: unsafe {{ core::mem::transmute::<unsafe extern "C" fn() -> i32, {sig}>(mod_pad_unsupported) }},' for n, sig, _ in PAD_FIELDS]
init += ["    key_identity: mod_key_identity,"]
lines[i_init + 1 : i_init + 1] = init

# 4. report level 33
i_lvl = find_one(r"^    level: if cfg!\(k6_packet_mailbox\)")
lines[i_lvl] = "    level: 33,"

p.write_bytes("\n".join(lines).encode("utf-8"))
print(f"key_identity added; padding {'added' if pad_needed else 'not needed (feature tail present)'}")
