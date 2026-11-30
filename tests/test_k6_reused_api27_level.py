"""Regression coverage for reusing the pinned Aura API27-generated checkout.

The older API18-23 EXPLORE overlays must not reject or downgrade the
full conditional API27 initializer. They must still reject malformed
or duplicated API27 expressions.
"""
from pathlib import Path
import importlib.util
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
AURA = ROOT / "firmware/k6-aura"
sys.path.insert(0, str(AURA))
from k6_api_level_guard import API27_LEVEL, has_pinned_api27_level

SCRIPTS = (
    "apply-explore-header-api.py",
    "apply-explore-engine-api.py",
    "apply-explore-ui-api.py",
)

def fixture_tree(tmp_path, level):
    here = tmp_path / "firmware/k6-aura"
    src = here / "build/aura-fd6818b-port/src"
    for sub in ("app", "ui"):
        (src / sub).mkdir(parents=True, exist_ok=True)
    for name in (*SCRIPTS, "k6_api_level_guard.py", "explore-small-font.rs.inc"):
        shutil.copyfile(AURA / name, here / name)
    # These declarations, callbacks and UI functions exist in a fully
    # installed generated image, but can be tested without an Aura checkout.
    source = (
        '        pub tone_stop: unsafe extern "C" fn(),\n'
        '        pub lcd_explore_header: unsafe extern "C" fn(*const u8, u32, i32),\n'
        '        pub explore_xs_defaults: unsafe extern "C" fn(*mut core::ffi::c_void),\n'
        '        pub explore_ex_cw: unsafe extern "C" fn(*mut core::ffi::c_void, u32, *const u8),\n'
        '        pub lcd_explore_frame: unsafe extern "C" fn(*const super::ModExploreFrame),\n'
        '        pub fn kmx_xs_defaults(scan: *mut core::ffi::c_void);\n'
        'static MOD_API: ffi::K6Api = ffi::K6Api {\n'
        + level + "\n"
        '    tone_stop: mod_tone_stop,\n'
        '    lcd_explore_header: mod_lcd_explore_header,\n'
        '    explore_xs_defaults: ffi::kmx_xs_defaults,\n'
        '    explore_ex_cw: ffi::ex_cw,\n'
        '    lcd_explore_frame: mod_lcd_explore_frame,\n'
        '};\n'
        'unsafe extern "C" fn mod_lcd_explore_header(band: *const u8, found: u32, gaze: i32) {}\n'
        'pub struct ModExploreFrame {}\n'
        '    pub explore: *const ModExploreFrame,\n'
        '    explore: core::ptr::null(),\n'
        '    s.explore = core::ptr::null();\n'
        'unsafe extern "C" fn mod_lcd_explore_frame(frame: *const ModExploreFrame) {}\n'
    )
    pager = src / "app/pager.rs"
    pager.write_text(source)
    (src / "ui/glyph.rs").write_text("pub fn text_small_page() {}\n")
    (src / "ui/pager.rs").write_text(
        "fn placeholder() { draw_explore_page(buf, page, frame); }\n"
    )
    return here, pager

def run_patcher(here, name):
    return subprocess.run(
        [sys.executable, str(here / name)],
        capture_output=True, text=True, timeout=15,
    )

def test_api27_guard_requires_complete_unique_initializer():
    full = 'static MOD_API: ffi::K6Api = ffi::K6Api {\n' + API27_LEVEL + '\n};\n'
    assert has_pinned_api27_level(full)
    for bad in (
        full.replace('{ 27 }', '{ 28 }'),
        full.replace(' else if cfg!(k6_mode_registry)', ' if cfg!(k6_mode_registry)'),
        full.replace(' { 23 } else { 9 },', ' { 23 },'),
        full.replace(API27_LEVEL, API27_LEVEL + '\n' + API27_LEVEL),
        full + full,
        API27_LEVEL + "\n",
    ):
        assert not has_pinned_api27_level(bad)

def test_three_explore_patchers_accept_and_preserve_reused_api27(tmp_path):
    here, pager = fixture_tree(tmp_path, API27_LEVEL)
    original = pager.read_bytes()
    for _ in range(2):
        for name in SCRIPTS:
            result = run_patcher(here, name)
            assert result.returncode == 0, (name, result.stdout, result.stderr)
        assert pager.read_bytes() == original
    assert has_pinned_api27_level(pager.read_text())

@pytest.mark.parametrize("invalid", [
    API27_LEVEL.replace('{ 27 }', '{ 28 }'),
    API27_LEVEL.replace('else if cfg!(k6_mode_registry)', 'else cfg!(k6_mode_registry)'),
])
def test_explore_header_rejects_unknown_api_chain_without_source_mutation(tmp_path, invalid):
    here, pager = fixture_tree(tmp_path, invalid)
    original = pager.read_bytes()
    result = run_patcher(here, SCRIPTS[0])
    assert result.returncode != 0
    assert "cannot locate FD6818B API level 18/19" in result.stderr
    assert pager.read_bytes() == original

def test_old_api18_is_still_advanced_to_api21(tmp_path):
    here, pager = fixture_tree(
        tmp_path, '    level: if cfg!(feature = "fd6818b") { 18 } else { 9 },'
    )
    for name in SCRIPTS:
        result = run_patcher(here, name)
        assert result.returncode == 0, (name, result.stderr)
    assert 'level: if cfg!(feature = "fd6818b") { 21 } else { 9 },' in pager.read_text()

def test_native_inbox_tim17_extension_is_strictly_idempotent():
    path = AURA / "apply-native-inbox-build.py"
    spec = importlib.util.spec_from_file_location("k6_native_inbox_builder_api27", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    anchor = "    // scheduler + main loop\n    let mut scheduler = scheduler::Scheduler::new();"
    installed = (
        "    // scheduler + main loop\n" + mod.MAIN_INIT +
        "    let mut scheduler = scheduler::Scheduler::new();"
    )
    extended = installed.replace(
        '        fn k6_shared_probe_packet_failure() -> i32;\n',
        '        fn k6_shared_probe_packet_failure() -> i32;\n'
        + mod.TIM17_UNREAD_DECL,
    )
    mark = "K6_NATIVE_INBOX_RESIDENT_BEGIN"
    assert mod.one_or_installed(installed, mark, anchor, installed) == installed
    assert mod.one_or_installed(extended, mark, anchor, installed) == extended
    with pytest.raises(ValueError, match="incomplete or duplicated"):
        mod.one_or_installed(extended + mod.TIM17_UNREAD_DECL, mark, anchor, installed)
    with pytest.raises(ValueError, match="incomplete or duplicated"):
        mod.one_or_installed(
            extended.replace('fn k6_shared_probe_init() -> i32;', 'fn unrelated_init() -> i32;'),
            mark, anchor, installed,
        )


def test_repair_only_exact_repeated_api27_26_prefix():
    from k6_api_level_guard import API27_PREFIX, API27_SUFFIX, normalize_repeated_api27_level
    canonical = (
        'static MOD_API: ffi::K6Api = ffi::K6Api {\n'
        + API27_LEVEL + '\n};\n'
    )
    duplicated = canonical.replace(
        API27_LEVEL, '    level: ' + API27_PREFIX * 2 + API27_SUFFIX
    )
    assert normalize_repeated_api27_level(duplicated) == canonical
    assert normalize_repeated_api27_level(canonical) == canonical
    assert has_pinned_api27_level(normalize_repeated_api27_level(duplicated))
    altered = duplicated.replace(' { 23 } else { 9 },', ' { 23 },')
    assert normalize_repeated_api27_level(altered) == altered
    assert not has_pinned_api27_level(altered)


def test_native_inbox_dispatch_replays_with_headroom_marker():
    import ast
    path = ROOT / "tools/k6_native_inbox_probe.py"
    spec = importlib.util.spec_from_file_location("k6_native_inbox_dispatch_reused", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    bodies = [
        node.value for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and node.value.startswith(
            '#[cfg(k6_native_inbox)]\n#[inline(never)]\nfn dispatch_inbox('
        )
    ]
    assert len(bodies) == 1
    old = 'fn dispatch_settings(app: &mut App, syst: &mut SYST, ev: KeyEvent) {'
    whole = bodies[0]
    assert whole.endswith(old)
    body = whole[:-len(old)]
    marker = mod.HEADROOM_MARK
    desired = body + marker + old
    # Fresh checkout: the Inbox is inserted *before* the settings marker.
    assert mod.install_inbox_dispatch(marker + old, old, whole) == desired
    # One prior build: the marker sat on Inbox instead; move it.
    assert mod.install_inbox_dispatch(marker + body + old, old, whole) == desired
    # Two prior builds: duplicated handler with a headroom marker between.
    stale = body + marker + body + marker + old
    assert mod.install_inbox_dispatch(stale, old, whole) == desired
    # Repeated clean build must be byte-identical.
    assert mod.install_inbox_dispatch(desired, old, whole) == desired
    broken = body + marker + body.replace('app.inbox_index.min(count-1)', 'app.inbox_index.min(count)') + marker + old
    with pytest.raises(ValueError, match='partial or duplicated'):
        mod.install_inbox_dispatch(broken, old, whole)


def test_tim17_installer_accepts_full_installed_overlay_once(tmp_path):
    path = AURA / "apply-inbox-led-tim17.py"
    spec = importlib.util.spec_from_file_location("k6_inbox_tim17_reused", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = tmp_path / "flashlight.rs"
    full = "start\n" + mod.DEVICE_FIELDS + "    on: bool,\nend\n"
    src.write_text(full)
    mod.replace_one(src, "    on: bool,\n", mod.DEVICE_FIELDS + "    on: bool,\n")
    assert src.read_text() == full
    src.write_text(full + full)
    with pytest.raises(ValueError, match='Duplicated TIM17'):
        mod.replace_one(src, "    on: bool,\n", mod.DEVICE_FIELDS + "    on: bool,\n")
