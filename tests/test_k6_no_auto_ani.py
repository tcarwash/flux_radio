"""Retired automatic DTMF ANI must not reappear on generated Aura rebuilds."""
from pathlib import Path
import subprocess
import sys
import textwrap

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "firmware/k6-aura/apply-no-auto-ani.py"


def test_auto_ani_patch_idempotent_and_retains_manual_dtmf(tmp_path):
    src = tmp_path / "src"
    for folder in ("app", "device"):
        (src / folder).mkdir(parents=True)
    examples = {
        "app/settings.rs": """pub enum SettingItem {
    Sql,
    AniTx,
    AniCall,
}
pub enum SettingsGroup {
    Radio,
    Ani,
}
pub const SETTINGS_GROUPS: [SettingsGroup; 7] = [
    SettingsGroup::Radio,
    SettingsGroup::Ani,
];
pub const SETTINGS_ORDER: [SettingItem; 56] = [
    SettingItem::Sql,
    SettingItem::AniTx,
    SettingItem::AniCall,
];
impl SettingsGroup {
    fn labels() {
            SettingsGroup::Ani => "ANI",
            SettingsGroup::Ani => &[SettingItem::AniTx, SettingItem::AniCall],
            SettingItem::AniTx => "ANI-TX",
            SettingItem::AniCall => "CALL",
    }
}
""",
        "app/settings_ops.rs": """fn sample() {
        SettingItem::AniTx => app.settings.ani_tx as i32,
        SettingItem::AniCall => side.ani_target.map_or(-1, |t| t as i32),
        | SettingItem::AniTx
        SettingItem::AniCall => clamp_step(
            cur,
            up,
            -1,
            crate::flash_map::addr::CONTACT_COUNT as i32 - 1,
        ),
        SettingItem::AniCall | SettingItem::RxCts | SettingItem::TxCts => -1,
        SettingItem::AniTx => app.settings.ani_tx = v != 0,
        SettingItem::AniCall => {
            app.sides[app.master].ani_target = (v >= 0).then_some(v as u8);
            app.commit_side_change(syst);
        }
        SettingItem::AniTx => 30,
        SettingItem::AniCall => 31,
}
""",
        "app/chanmgr.rs": """enum Field {
    AniCall,
}
const BASE_FIELDS: [Field; 12] = [
    Field::AniCall,
];
fn sample() {
        Field::AniCall => "CALL",
                | Field::AniCall
        Field::AniCall => edit.working.ani_target().map_or(-1, |t| t as i32),
        Field::AniCall => clamp_step(cur, up, -1, flash_map::addr::CONTACT_COUNT as i32 - 1),
        Field::RxCts | Field::TxCts | Field::AniCall => -1,
        Field::AniCall => edit.working.set_ani_target((v >= 0).then_some(v as u8)),
        Field::AniCall => match edit.working.ani_target() {
            Some(t) => {
                let _ = ui_out!(w, "#{:02}", t + 1);
            }
            None => {
                let _ = ui_out!(w, "NONE");
            }
        },
}
""",
        "app/contacts.rs": """fn sample() {
        // asterisk key to select contect to call
        KeyId::Asterisk if ev.kind == KeyEventKind::Single => {
            let contact = app.storage_mut().read_contact(selected);
            if !contact.is_empty() {
                app.set_ani_target_override(contact.id());
                app.mode = Mode::Standby;
                app.reset_key_idle();
            }
            app.contacts.phase = Phase::List { selected };
        }
}
""",
        "app/tx.rs": """pub(super) fn set_ani_target_override(app: &mut App, id: [u8; 3]) {
    app.ani_target_override = Some(id);
}

fn resolve_ani_target(app: &mut App) -> Option<[u8; 3]> {
    if let Some(id) = app.ani_target_override {
        return Some(id);
    }
    let idx = app.sides[app.master].ani_target?;
    let contact = app.storage.read_contact(idx);
    (!contact.is_empty()).then(|| contact.id())
}

fn sample() {
            if let Some(dial) = app.dtmf_dial.take() {
                let digits = &dial.digits[..dial.len];
                if dial.len == 3 {
                    let target = [digits[0], digits[1], digits[2]];
                    app.ani_target_override = Some(target);
                    app.radio.send_ani(syst, target);
                } else if dial.len > 0 {
                    app.radio.send_dtmf_digits(syst, digits);
                }
            } else if app.settings.ani_tx {
                if let Some(target) = resolve_ani_target(app) {
                    app.radio.send_ani(syst, target);
                }
            }
}
""",
        "device/radio.rs": """fn sample() {}
    pub fn send_dtmf_digits(&mut self, syst: &mut SYST, digits: &[u8]) {
        self.fd6818.enter_dtmf_mode(syst, true);
    }

    pub fn send_ani(&mut self, syst: &mut SYST, target: [u8; 3]) {
        let digits = [target[0], target[1], target[2]];
        self.send_dtmf_digits(syst, &digits);
    }

""",
        "flash_map.rs": """struct Settings {
    /// Auto-send our own ANI frame (`[call target] + separator +
    /// [machine id]`) on PTT press. The call target itself is per-side
    /// (`Channel`/`VfoMode::ani_target`, or a runtime override); this is
    /// just the master on/off switch.
    pub ani_tx: bool,
}
impl Settings {
        ani_tx: false,
        ani_tx: buf[25] != 0,
        buf[25] = self.ani_tx as u8;
        buf[26] = self.rptrl;
}
""",
    }
    for name, source in examples.items():
        (src / name).write_text(source)

    def apply():
        subprocess.run([sys.executable, str(PATCH), str(tmp_path)],
                       capture_output=True, check=True)

    apply()
    first = {name: (src / name).read_text() for name in examples}
    apply()
    assert first == {name: (src / name).read_text() for name in examples}
    assert "SettingItem::Ani" not in first["app/settings.rs"]
    assert "SettingsGroup::Ani" not in first["app/settings.rs"]
    assert "Field::AniCall" not in first["app/chanmgr.rs"]
    assert "set_ani_target_override" not in first["app/contacts.rs"]
    assert "send_ani" not in first["app/tx.rs"]
    assert "app.settings.ani_tx" not in first["app/tx.rs"]
    assert "app.radio.send_dtmf_digits(syst, digits)" in first["app/tx.rs"]
    assert "pub fn send_dtmf_digits" in first["device/radio.rs"]
    assert "pub fn send_ani" not in first["device/radio.rs"]
    assert "buf[25] = 0;" in first["flash_map.rs"]
    assert "buf[26] = self.rptrl" in first["flash_map.rs"]


def test_legacy_settings_bytes_and_abi_remain_reserved():
    sys.path.insert(0, str(ROOT / "tools"))
    from k6_settings_page import NAMES
    assert NAMES.index("AniTx") == 30
    assert NAMES.index("AniCall") == 31
    api = (ROOT / "c/k6/k6_mod.h").read_text()
    assert "KM_SETTINGS_ANI_TX" not in api
    assert "#define KM_SETTINGS_RESERVED_25 25u" in api
    builder = (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()
    assert 'apply-no-auto-ani.py' in builder
    action = (ROOT / "firmware/k6-aura/apply-action-beep.py").read_text()
    assert "SETTINGS_ORDER: [SettingItem; 54]" in action
