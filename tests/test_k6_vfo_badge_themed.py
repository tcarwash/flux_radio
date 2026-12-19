"""Native unread badge is shared between factory and Designer VFO drawings."""
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
BUILDER=ROOT/"firmware/k6-aura/apply-native-inbox-build.py"

def builder():
    spec=importlib.util.spec_from_file_location("k6_badge_builder",BUILDER)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def fixture(tmp_path):
    work=tmp_path/"aura-fd6818b-port"
    ui=work/"src/ui"
    app=work/"src/app"
    ui.mkdir(parents=True)
    app.mkdir(parents=True)
    (ui/"standby.rs").write_text("""
pub fn draw_standby<D>(lcd: &mut D, app: &app::App)
where D: DrawTarget<Color = BinaryColor>
{
    draw_status_bar(lcd, app);
    draw_vfo_band(lcd, app, 1, top1);
}
""")
    (app/"keys.rs").write_text("""
fn on_long_key(app: &mut App, key: KeyId) {
    match key {
            KeyId::Asterisk => app.key_lock = true,
        _ => {}
    }
}
""")
    (ui/"mod.rs").write_text("""
fn draw<DI: WriteOnlyDataCommand>(display: &mut Display<'_, DI>, app: &mut app::App) {
    let themed = designer::draw(display.as_draw_target(), app);
    if !themed { draw_standby(display.as_draw_target(), &*app); }
}
""".replace("    if !themed", "            if !themed"))
    return work

def test_factory_and_designer_use_single_private_read_only_badge(tmp_path):
    b=builder()
    work=fixture(tmp_path)
    b.patch_badge(work)
    factory=(work/"src/ui/standby.rs").read_text()
    dispatch=(work/"src/ui/mod.rs").read_text()
    assert factory.count("K6_SHARED_VFO_BADGE_BEGIN")==1
    assert factory.count("fn k6_shared_vfo_unread() -> u32")==1
    assert factory.count("fn draw_unread_badge")==1
    assert factory.count("draw_unread_badge(lcd)")==1
    assert 'lcd.fill_solid(&Rectangle::new(Point::new(73,0),Size::new(7,8))' in factory
    assert 'Text::new("!"' in factory
    assert "standby::draw_unread_badge(display.as_draw_target())" in dispatch
    assert "if themed {" in dispatch
    assert "if !themed {" in dispatch
    assert dispatch.count("standby::draw_unread_badge")==1
    assert '#[cfg(k6_shared_vfo_badge)]' in factory
    assert '#[cfg(k6_shared_vfo_badge)]' in dispatch
    before=(factory,dispatch)
    b.patch_badge(work)
    assert before==((work/"src/ui/standby.rs").read_text(),
                   (work/"src/ui/mod.rs").read_text())

def test_rejects_foreign_factory_badge_or_changed_designer_dispatch(tmp_path):
    b=builder()
    work=fixture(tmp_path)
    factory=work/"src/ui/standby.rs"
    factory.write_text(factory.read_text()+"\n    // K6_SHARED_VFO_BADGE_BEGIN\n")
    with pytest.raises(ValueError,match="ambiguous"):
        b.patch_badge(work)
    factory.write_text(factory.read_text().replace(
        "    // K6_SHARED_VFO_BADGE_BEGIN\n", ""))
    ui=work/"src/ui/mod.rs"
    ui.write_text(ui.read_text().replace(
        "if !themed { draw_standby(display.as_draw_target(), &*app); }",
        "if !themed { other_standby(display.as_draw_target(), &*app); }"))
    with pytest.raises(ValueError,match="Designer VFO dispatch anchor"):
        b.patch_badge(work)


def test_existing_generated_badge_fails_closed_when_duplicated(tmp_path):
    b=builder()
    work=fixture(tmp_path)
    b.patch_badge(work)
    factory=work/"src/ui/standby.rs"
    factory.write_text(factory.read_text()+b.SHARED_BADGE_DRAW)
    with pytest.raises(ValueError,match="partial or duplicated"):
        b.patch_badge(work)
