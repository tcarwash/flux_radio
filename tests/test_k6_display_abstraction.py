"""Tests for generic display abstraction (c/k6/k6_display.h) and simulator color preview."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from sim.k6ide import K6Workbench, create_app


C_SOURCE = r'''
#include <stdint.h>
#include "k6_display.h"

int main(void) {
  k6_disp_info_t mono = k6_disp_info_k6_mono();
  k6_disp_info_t color = k6_disp_info_uv21_color();
  uint16_t palette[K6_COLOR_ROLE_COUNT] = {
    K6_RGB565(10, 20, 24),   /* BG */
    K6_RGB565(94, 242, 214), /* FG */
    K6_RGB565(120, 140, 140),/* MUTED */
    K6_RGB565(20, 50, 60),   /* HEADER_BG */
    K6_RGB565(255, 255, 255),/* HEADER_FG */
    K6_RGB565(200, 241, 105),/* ACCENT */
    K6_RGB565(100, 214, 163),/* RX_ACTIVE */
    K6_RGB565(255, 120, 107),/* TX_ACTIVE */
    K6_RGB565(255, 184, 77), /* WARN */
    K6_RGB565(255, 64, 64)   /* ERR */
  };

  if (mono.width != 128u || mono.height != 64u || mono.bpp != 1u || (mono.flags & K6_DISP_FLAG_COLOR))
    return 1;
  if (color.width != 128u || color.height != 160u || color.bpp != 16u || !(color.flags & K6_DISP_FLAG_COLOR))
    return 2;
  if (k6_disp_role_to_1bpp(K6_COLOR_BG) != 0u || k6_disp_role_to_1bpp(K6_COLOR_FG) != 1u)
    return 3;
  if (k6_disp_role_to_rgb565(K6_COLOR_BG, palette) != palette[K6_COLOR_BG])
    return 4;
  if (k6_disp_role_to_rgb565(K6_COLOR_TX_ACTIVE, palette) != palette[K6_COLOR_TX_ACTIVE])
    return 5;
  if (k6_disp_role_to_rgb565(K6_COLOR_BG, 0) != 0x0000u)
    return 6;
  if (k6_disp_wf_heat_rgb565(0u) == k6_disp_wf_heat_rgb565(255u))
    return 7;
  return 0;
}
'''


def test_c_display_abstraction_header(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "disp.c"
    exe = tmp_path / "disp"
    src.write_text(C_SOURCE)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "c/k6"), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)


class _DummyWorkbench:
    def state(self):
        return {"running": True, "powered_off": False, "profile": "base", "profiles": []}

    def screen_svg(self, palette="mono-k6"):
        bg, fg = K6Workbench.DISPLAY_PALETTES.get(palette, K6Workbench.DISPLAY_PALETTES["mono-k6"])
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 64"><rect width="128" height="64" fill="{bg}"/><g fill="{fg}"></g></svg>'


def test_k6ide_palette_and_targets_routes():
    app = create_app(_DummyWorkbench())
    client = app.test_client()

    mono = client.get("/api/screen.svg")
    assert mono.status_code == 200
    assert b"#dddcc8" in mono.data

    cyan = client.get("/api/screen.svg?palette=uv21-cyan")
    assert cyan.status_code == 200
    assert b"#0a1418" in cyan.data and b"#5ef2d6" in cyan.data

    targets = client.get("/api/targets")
    assert targets.status_code == 200
    payload = targets.get_json()
    assert payload["default_target"] == "k6-fd6818b"
    assert "uv21-generic" in payload["targets"]
