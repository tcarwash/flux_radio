"""Tests for Flux Board/RF HAL (k6_hal.h) across K6 mono and UV-21 color targets."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]

C_SOURCE = r'''
#include <stdint.h>
#include "k6_hal.h"

static k6_disp_info_t k6_disp(void *ctx) { (void)ctx; return k6_disp_info_k6_mono(); }
static k6_disp_info_t uv21_disp(void *ctx) { (void)ctx; return k6_disp_info_uv21_color(); }
static int noop_flush(void *ctx) { (void)ctx; return 0; }
static int noop_tune(void *ctx, uint32_t hz, int wide) { (void)ctx; (void)hz; (void)wide; return 0; }
static int noop_rssi(void *ctx) { (void)ctx; return -110; }
static int noop_tx_on(void *ctx, uint32_t max_ms) { (void)ctx; (void)max_ms; return -1; }
static void noop_tx_off(void *ctx) { (void)ctx; }
static int noop_read(void *ctx, uint32_t a, uint8_t *o, uint32_t n) {
  (void)ctx; (void)a; (void)o; (void)n; return 0;
}

int main(void) {
  k6_hal_t k6b = {
    K6_HAL_ABI_VERSION, 0x4829u,
    K6_HAL_CAP_FSK_RAW | K6_HAL_CAP_AFSK | K6_HAL_CAP_TXDOG | K6_HAL_CAP_SPILIB,
    "k6-fd6818b", 0, k6_disp, noop_flush, noop_tune, noop_rssi, noop_tx_on, noop_tx_off, noop_read
  };
  k6_hal_t uv21 = {
    K6_HAL_ABI_VERSION, 0u,
    K6_HAL_CAP_COLOR_TFT | K6_HAL_CAP_TXDOG | K6_HAL_CAP_SPILIB,
    "uv21-generic", 0, uv21_disp, noop_flush, noop_tune, noop_rssi, noop_tx_on, noop_tx_off, noop_read
  };
  k6_hal_t bad_color = uv21;
  bad_color.disp_info = k6_disp;

  if (k6_hal_validate(&k6b) != 0) return 1;
  if (k6_hal_validate(&uv21) != 0) return 2;
  if (k6_hal_validate(&bad_color) == 0) return 3;
  if (k6_hal_validate(0) == 0) return 4;
  return 0;
}
'''


def test_k6_hal_validation_mono_and_uv21_color(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "hal.c"
    exe = tmp_path / "hal"
    src.write_text(C_SOURCE)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
         "-I", str(ROOT / "c/k6"), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stderr)
