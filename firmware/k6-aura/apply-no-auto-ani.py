#!/usr/bin/env python3
"""Remove automatic DTMF ANI TX and contact selective calling from Flux Aura.

Runs after source overlays. Do not alter packed channel/VFO layouts or DTMF
receiving, manual dialing, CTCSS/DCS, APRS, or module APIs. Re-runnable.
"""
from pathlib import Path
import re
import sys

root=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/"build/aura-fd6818b-port"
src=root/"src"

def update(path,fn):
    p=src/path
    old=p.read_text()
    new=fn(old)
    if new!=old:p.write_text(new)
    return new

def clean_settings(s):
    s=re.sub(r"(?m)^    Ani(?:Tx|Call),\n", "", s)
    s=re.sub(r"(?m)^    Ani,\n", "", s)
    s=re.sub(r"(?m)^    SettingsGroup::Ani,\n", "", s)
    s=s.replace("SETTINGS_GROUPS: [SettingsGroup; 7]", "SETTINGS_GROUPS: [SettingsGroup; 6]")
    s=s.replace("SETTINGS_ORDER: [SettingItem; 56]", "SETTINGS_ORDER: [SettingItem; 54]")
    s=re.sub(r"(?m)^\s*SettingItem::Ani(?:Tx|Call),\n", "", s)
    s=re.sub(r"(?m)^\s*SettingsGroup::Ani => &\[SettingItem::AniTx, SettingItem::AniCall\],\n", "", s)
    s=re.sub(r'(?m)^\s*SettingsGroup::Ani => "ANI",\n', "", s)
    s=re.sub(r'(?m)^\s*SettingItem::Ani(?:Tx|Call) => "[^"]+",\n', "", s)
    assert "SettingItem::Ani" not in s and "SettingsGroup::Ani" not in s
    return s

def clean_ops(s):
    s=re.sub(r"(?m)^\s*SettingItem::AniTx => app\.settings\.ani_tx as i32,\n", "", s)
    s=re.sub(r"(?m)^\s*SettingItem::AniCall => side\.ani_target\.map_or\(-1, \|t\| t as i32\),\n", "", s)
    s=re.sub(r"(?m)^\s*\| SettingItem::AniTx\n", "", s)
    s=re.sub(r"(?ms)^        SettingItem::AniCall => clamp_step\(\n.*?^        \),\n", "", s)
    s=s.replace("SettingItem::AniCall | SettingItem::RxCts | SettingItem::TxCts",
                "SettingItem::RxCts | SettingItem::TxCts")
    s=re.sub(r"(?m)^\s*SettingItem::AniTx => app\.settings\.ani_tx = v != 0,\n", "", s)
    s=re.sub(r"(?ms)^        SettingItem::AniCall => \{\n.*?^        \}\n", "", s)
    s=re.sub(r"(?m)^\s*SettingItem::Ani(?:Tx|Call) => \d+,\n", "", s)
    assert "SettingItem::Ani" not in s
    return s

def clean_channel(s):
    s=re.sub(r"(?m)^    AniCall,\n", "", s)
    s=re.sub(r"(?m)^\s*Field::AniCall,\n", "", s)
    s=s.replace("BASE_FIELDS: [Field; 12]", "BASE_FIELDS: [Field; 11]")
    s=re.sub(r'(?m)^\s*Field::AniCall => "CALL",\n', "", s)
    s=re.sub(r"(?m)^\s*\| Field::AniCall\n", "", s)
    s=re.sub(r"(?m)^\s*Field::AniCall => edit\.working\.ani_target\(\)\.map_or\(-1, \|t\| t as i32\),\n", "", s)
    s=re.sub(r"(?m)^\s*Field::AniCall => clamp_step\(cur, up, -1, flash_map::addr::CONTACT_COUNT as i32 - 1\),\n", "", s)
    s=s.replace("RxCts | TxCts | AniCall","RxCts | TxCts")
    s=s.replace("RxCts`/`TxCts`/`AniCall`","RxCts`/`TxCts`")
    s=s.replace("Field::RxCts | Field::TxCts | Field::AniCall","Field::RxCts | Field::TxCts")
    s=re.sub(r"(?m)^\s*Field::AniCall => edit\.working\.set_ani_target\(\(v >= 0\)\.then_some\(v as u8\)\),\n", "", s)
    s=re.sub(r"(?ms)^        Field::AniCall => match edit\.working\.ani_target\(\) \{\n.*?^        \},\n", "", s)
    assert "Field::AniCall" not in s
    return s

def clean_contacts(s):
    s=re.sub(
        r"(?ms)^        // asterisk key to select contect to call\n"
        r"        KeyId::Asterisk if ev\.kind == KeyEventKind::Single => \{\n.*?^        \}\n", "", s)
    assert "set_ani_target_override" not in s
    return s

def clean_tx(s):
    s=re.sub(r"(?ms)^fn resolve_ani_target\(app: &mut App\) -> Option<\[u8; 3\]> \{\n.*?^\}\n\n", "", s)
    old="""                if dial.len == 3 {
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
            }"""
    new="""                if dial.len > 0 {
                    // All manually dialed DTMF digits, including exactly
                    // three, are literal. Never convert to an ANI ID burst.
                    app.radio.send_dtmf_digits(syst, digits);
                }
            }"""
    if old in s:s=s.replace(old,new)
    assert "app.settings.ani_tx" not in s and "send_ani" not in s and "resolve_ani_target(" not in s
    assert "app.radio.send_dtmf_digits(syst, digits);" in s
    return s

def clean_radio(s):
    s=re.sub(r"(?ms)^    pub fn send_ani\(&mut self, syst: &mut SYST, target: \[u8; 3\]\) \{\n.*?^    \}\n\n", "", s)
    assert "pub fn send_ani(" not in s
    assert "pub fn send_dtmf_digits(" in s
    return s

def clean_storage(s):
    s=re.sub(r"(?ms)^    /// Auto-send our own ANI frame \(.*?^    pub ani_tx: bool,\n", "", s)
    s=re.sub(r"(?m)^\s*ani_tx: false,\n", "", s)
    s=re.sub(r"(?m)^\s*ani_tx: buf\[25\] != 0,\n", "", s)
    s=s.replace("buf[25] = self.ani_tx as u8;", "buf[25] = 0; // retired automatic ANI-TX flag, fixed layout")
    assert "ani_tx" not in s
    return s

update("app/settings.rs",clean_settings)
update("app/settings_ops.rs",clean_ops)
update("app/chanmgr.rs",clean_channel)
update("app/contacts.rs",clean_contacts)
update("app/tx.rs",clean_tx)
update("device/radio.rs",clean_radio)
update("flash_map.rs",clean_storage)
print("Removed automatic ANI TX/CALL; manual DTMF and fixed storage layout retained")
