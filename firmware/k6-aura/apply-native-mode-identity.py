#!/usr/bin/env python3
"""Preserve unimplemented logical mode IDs in the native host, fail closed.

This is the persistence/inhibition boundary, not a resident-mode dispatcher.
"""
from pathlib import Path

root = Path(__file__).parent / "build/aura-fd6818b-port/src"

def edit(path, old, new, count=1):
    p = root / path
    s = p.read_text()
    if s.count(new) == count:
        return
    if s.count(old) != count:
        raise SystemExit(f"{path}: expected {count} anchor(s): {old}")
    p.write_text(s.replace(old, new))

for driver in ("fd6818", "fd6818b"):
    p = f"drivers/{driver}.rs"
    edit(p, "    Cwf,\n}", "    Cwf,\n    /// Saved logical mode without a qualified native provider.\n    Unavailable(u8),\n}")
    edit(p, "                Modulation::Fm | Modulation::Cwf => {}", "                Modulation::Fm | Modulation::Cwf => {}\n                Modulation::Unavailable(_) => af_out = AF_OUT_BASE | AF_STATE_MUTE,")
edit("app/convert.rs", "        _ => Modulation::Fm,\n    }\n}\n\npub(super) fn modulation_to_raw", "        0 => Modulation::Fm,\n        _ => Modulation::Unavailable(raw),\n    }\n}\n\npub(super) fn modulation_to_raw")
edit("app/convert.rs", "        Modulation::Cwf => 4,", "        Modulation::Cwf => 4,\n        Modulation::Unavailable(raw) => raw,")
# Untagged stock records remain FM. Tagged records use the shared lossless codec.
p = root / "app/side.rs"
s = p.read_text()
old = """            self.cfg.modulation = match ch.decoder_code as u8 {
                1 => Modulation::Am,
                2 => Modulation::Usb,
                3 => Modulation::Cw,
                4 => Modulation::Cwf,
                _ => Modulation::Fm,
            };"""
new = "            self.cfg.modulation = super::convert::modulation_from_raw(ch.decoder_code as u8);"
if old in s:
    p.write_text(s.replace(old, new, 1))
elif new not in s:
    raise SystemExit("channel mode anchor missing")
# Prevent leaking an unavailable (or native) channel mode into the VFO on V/M.
edit("app/side.rs", "pub(super) struct VfoBackup {", "pub(super) struct VfoBackup {\n    pub modulation: Modulation,")
edit("app/side.rs", "        self.vfo_backup = VfoBackup {", "        if vfo.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 {\n            self.cfg.modulation = super::convert::modulation_from_raw(vfo.decoder_code as u8);\n        }\n        self.vfo_backup = VfoBackup {\n            modulation: self.cfg.modulation,")
edit("app/side.rs", "        vfo.set_ani_target(self.ani_target);", "        vfo.set_ani_target(self.ani_target);\n        vfo.decoder_code = 0xBF6D_0000 | super::convert::modulation_to_raw(if self.vfo_chan == ChVfoMode::Vfo { self.cfg.modulation } else { self.vfo_backup.modulation }) as u32;")
edit("app/side.rs", "        let backup = self.vfo_backup;", "        let backup = self.vfo_backup;\n        self.cfg.modulation = backup.modulation;")
edit("app/mod.rs", "                vfo_backup: side::VfoBackup {", "                vfo_backup: side::VfoBackup {\n                    modulation: default_cfg.modulation,", 2)
edit("app/side_ops.rs", "            s.vfo_backup = side::VfoBackup {", "            s.vfo_backup = side::VfoBackup {\n                modulation: s.cfg.modulation,")
edit("app/keys.rs", "    side.vfo_backup = super::side::VfoBackup {", "    side.vfo_backup = super::side::VfoBackup {\n        modulation: side.cfg.modulation,", 2)
edit("app/mod.rs", "                s.cfg.modulation = modulation_from_raw(state[6 + half]);\n                if is_channel && !storage.is_channel_empty(num) {", "                if !is_channel {\n                    s.cfg.modulation = modulation_from_raw(state[6 + half]);\n                    s.vfo_backup.modulation = s.cfg.modulation;\n                }\n                if is_channel && !storage.is_channel_empty(num) {")
# Native side selection can explicitly exit an unavailable VFO; channel mode
# identity cannot be changed into FM by the mode key.
edit("app/side_ops.rs", "        Modulation::Cwf => Modulation::Fm,", "        Modulation::Cwf => Modulation::Fm,\n        Modulation::Unavailable(_) if s.vfo_chan == ChVfoMode::Channel => return,\n        Modulation::Unavailable(_) => Modulation::Fm,")
# The compact host keeps native scan entry and polling but previously
# removed its keypad dispatch, stranding the user in Mode::Scan.
edit("app/keys.rs", '        #[cfg(not(feature = "blowfang-host"))]\n        Mode::Scan => scan::dispatch(app, syst, ev),', '        // Native channel/frequency scan remains reachable in Flux.\n        Mode::Scan => scan::dispatch(app, syst, ev),')
# Scan ignores tagged modes without a native provider; manual recall retains them.
edit("app/scan.rs", "        if app.storage.read_channel(n).scan_add() {", "        let ch = app.storage.read_channel(n);\n        if ch.scan_add() && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 && ch.decoder_code as u8 > 4) {")
edit("app/scan.rs", "    let master = &app.sides[app.master];", "    let master = &app.sides[app.master];\n    if master.vfo_chan == ChVfoMode::Vfo && matches!(master.cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { return; }")
edit("app/scan.rs", "    app.mode = Mode::Scan;\n    app.input.clear();\n    app.sync_watching_to_master(syst);", "    app.mode = Mode::Scan;\n    app.input.clear();\n    if matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { hop(app, syst); } else { app.sync_watching_to_master(syst); }")
edit("ui/standby.rs", '        Modulation::Cwf => "CWF",', '        Modulation::Cwf => "CWF",\n        Modulation::Unavailable(_) => "N/A",')
# Normal and keyed PTT must refuse before changing RF state. The driver's
# existing modulation checks provide an independent second gate.
edit("app/tx.rs", "pub(super) fn set_ptt(app: &mut App, syst: &mut SYST, pressed: bool) {", "pub(super) fn set_ptt(app: &mut App, syst: &mut SYST, pressed: bool) {\n    if pressed && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { app.tx_prohibited = true; return; }")
edit("app/tx.rs", "fn set_cw_key(app: &mut App, syst: &mut SYST, down: bool) {", "fn set_cw_key(app: &mut App, syst: &mut SYST, down: bool) {\n    if down && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { app.tx_prohibited = true; return; }")
print("Applied lossless native mode identity and unavailable-mode guards")
