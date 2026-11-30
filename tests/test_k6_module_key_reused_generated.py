"""Regression tests for old, new, and invalid generated module-key overlays.

Exercise the exact patcher's settings/keyfn upgrade blocks without touching the
ignored Aura checkout or making unrelated generated files prerequisites.
"""
from pathlib import Path
import ast
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "firmware/k6-aura/apply-module-key-actions.py"
SCRIPT_TEXT = SCRIPT.read_text()
TREE = ast.parse(SCRIPT_TEXT)


def constant(name):
    for node in TREE.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return node.value.value
    raise AssertionError(f"missing patcher fixture {name}")


def run_section(root, section):
    # The production script's strict patch() function and the exact settings
    # or keyfn block are evaluated with a controlled synthetic source root.
    patch = SCRIPT_TEXT.split("def patch(path, old, new):", 1)[1].split(
        "# Existing byte assignments", 1
    )[0]
    prelude = "def patch(path, old, new):" + patch
    snippets = {
        "settings": SCRIPT_TEXT[
            SCRIPT_TEXT.index('old = """'):
            SCRIPT_TEXT.index('p = root / "app/keyfn.rs"')
        ],
        "keyfn": SCRIPT_TEXT[
            SCRIPT_TEXT.index('p = root / "app/keyfn.rs"'):
            SCRIPT_TEXT.index("# A registered module assignment")
        ],
    }
    namespace = {"root": root, "Path": Path}
    exec(compile(prelude + "\n" + snippets[section], str(SCRIPT), "exec"), namespace)


def setting_fixture(tmp_path, step, label):
    target = tmp_path / "app/settings_ops.rs"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "        SettingItem::Side1Short\n"
        "        | SettingItem::BandShort\n"
        "        | SettingItem::BandLong => {\n"
        + step + "\n        },\n"
        "        SettingItem::Side1Short\n"
        "        | SettingItem::BandShort\n"
        "        | SettingItem::BandLong => {\n"
        + label + "\n        }\n"
        "        SettingItem::FLock => {\n        }\n"
    )
    return target


def test_settings_upgrade_from_prepatch_source(tmp_path):
    old_step = constant("old")
    old_label = (
        '            let idx = current_value(app, item).clamp(0, 11) as u8;\n'
        '            let _ = write!(w, "{}", keyfn::from_u8(idx).label());'
    )
    target = setting_fixture(tmp_path, old_step, old_label)
    run_section(tmp_path, "settings")
    upgraded = target.read_text()
    assert upgraded.count("keyfn::step_assignment(cur, up, item == SettingItem::BandShort)") == 1
    assert upgraded.count("item == SettingItem::BandShort && idx == 9") == 1
    run_section(tmp_path, "settings")
    assert target.read_text() == upgraded


def test_settings_upgrade_from_previous_compact_source(tmp_path):
    two_arg = constant("new").replace(
        "keyfn::step_assignment(cur, up, item == SettingItem::BandShort)",
        "keyfn::step_assignment(cur, up)"
    )
    target = setting_fixture(tmp_path, two_arg, constant("legacy_label"))
    run_section(tmp_path, "settings")
    upgraded = target.read_text()
    assert upgraded.count("keyfn::step_assignment(cur, up, item == SettingItem::BandShort)") == 1
    assert upgraded.count("super::pager::key_surf_present()") == 1
    run_section(tmp_path, "settings")
    assert target.read_text() == upgraded


def test_settings_fails_closed_on_partial_guard(tmp_path):
    label = constant("updated_label").replace(
        'super::pager::key_module_label(idx).unwrap_or("UNAVAILABLE")',
        'super::pager::different_module_label(idx)'
    )
    setting_fixture(tmp_path, constant("new"), label)
    with pytest.raises(SystemExit, match="incomplete or duplicated"):
        run_section(tmp_path, "settings")


def test_settings_fails_closed_on_missing_anchor(tmp_path):
    setting_fixture(tmp_path, "no matching step assignment", constant("updated_label"))
    with pytest.raises(SystemExit, match="missing or ambiguous"):
        run_section(tmp_path, "settings")


def test_keyfn_legacy_helper_upgrade_and_idempotence(tmp_path):
    p = tmp_path / "app/keyfn.rs"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        'pub(super) fn step_assignment(cur: i32, up: bool) -> i32 {\n'
        '    let mut v = cur;\n'
        '    loop {\n'
        '        v += if up { 1 } else { -1 };\n'
        '        if !(0..255).contains(&v) { return cur; }\n'
        '        if v == 0 || from_u8(v as u8) != KeyFunction::None ||\n'
        '            super::pager::key_module_present(v as u8) { return v; }\n'
        '    }\n'
        '}\n'
    )
    run_section(tmp_path, "keyfn")
    patched = p.read_text()
    assert patched.count("step_assignment(cur: i32, up: bool, include_surf: bool)") == 1
    assert patched.count("include_surf && v == 9 && super::pager::key_surf_present()") == 1
    run_section(tmp_path, "keyfn")
    assert p.read_text() == patched


def test_keyfn_partial_legacy_helper_rejected(tmp_path):
    p = tmp_path / "app/keyfn.rs"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("pub(super) fn step_assignment(cur: i32, up: bool) -> i32 { bad }\n")
    with pytest.raises(SystemExit, match="ambiguous legacy"):
        run_section(tmp_path, "keyfn")


def test_related_patches_recognize_previously_transformed_hotkeys():
    beep = (ROOT / "firmware/k6-aura/apply-action-beep.py").read_text()
    host = (ROOT / "firmware/k6-aura/apply-host-feature-trim.py").read_text()
    assert "pager::key_module_present(raw)" in beep
    assert "ambiguous installed action-beep hook" in beep
    assert '"keyfn::step_assignment(cur, up" in s' in host
