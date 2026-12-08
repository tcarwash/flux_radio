"""K6 Rust/C display geometry overlay must be repeatable and fail closed."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("display_profile_overlay", ROOT / "firmware/k6-aura/apply-display-profile.py")
overlay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(overlay)

APP = """pub const MOD_LINES: usize = 6;
pub const MOD_COLS: usize = 21;
pub const WF_TOP: i32 = 21;
pub const WF_ROWS: i32 = 30;
"""
UI = """pub fn draw_mod_screen() {
    use app::pager::{MOD_COLS, MOD_GLYPH_COLS, MOD_LINES, WF_TOP};
    lcd.fill_solid(&Rectangle::new(Point::new(0, 0), Size::new(128, 64)), BinaryColor::Off).ok();
    lcd.fill_solid(&Rectangle::new(Point::new(0, 0), Size::new(128, 11)), BinaryColor::On).ok();
    let y = 9 + 10 * i as i32;
    let x0 = 6 * k as i32;
    let x0 = 6 * n as i32;
}
pub fn draw_mod_page() {
    use app::pager::{MOD_COLS, MOD_GLYPH_COLS, MOD_LINES, WF_TOP};
    let y = 9 + 10 * i as i32;
    let x0 = 6 * n as i32;
    let x1 = (x + w).min(128);
    rect(buf, 0, 0, 128, 11, true);
}
fn unrelated() { let y = 9 + 10 * i as i32; }
"""

def fixture(tmp_path):
    app = tmp_path / "app/pager.rs"
    ui = tmp_path / "ui/pager.rs"
    app.parent.mkdir()
    ui.parent.mkdir()
    app.write_text(APP)
    ui.write_text(UI)
    return app, ui

def test_overlay_is_idempotent(tmp_path):
    app, ui = fixture(tmp_path)
    overlay.apply(tmp_path)
    a, u = app.read_text(), ui.read_text()
    assert "MOD_SCREEN_WIDTH: i32 = 128" in a
    assert u.count("MOD_CELL_HEIGHT - 1 + MOD_CELL_HEIGHT * i as i32") == 2
    assert u.endswith("fn unrelated() { let y = 9 + 10 * i as i32; }\n")
    overlay.apply(tmp_path)
    assert (app.read_text(), ui.read_text()) == (a,u)

def test_overlay_rejects_geometry_and_missing_anchor(tmp_path):
    app, ui = fixture(tmp_path)
    header = tmp_path / "k6_mod.h"
    header.write_text(overlay.HEADER.read_text().replace("KM_LCD_WIDTH 128","KM_LCD_WIDTH 160"))
    with pytest.raises(ValueError, match="ABI review"):
        overlay.apply(tmp_path, header)
    assert app.read_text() == APP
    ui.write_text(UI.replace("rect(buf, 0, 0, 128, 11, true);",""))
    with pytest.raises(ValueError, match="renderer anchor"):
        overlay.apply(tmp_path)
    assert app.read_text() == APP
