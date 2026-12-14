"""Tests for Single-VFO optional secondary widget pane."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]

C_SOURCE = r'''
#include <string.h>
#include "k6_widget_pane.h"

int main(void) {
  k6wp_state_t s;
  char line[22];

  k6wp_init(&s);
  if (s.mode != K6_PANE_VFO_B) return 1;
  if (k6wp_format_line(&s, line, sizeof(line)) != 0) return 2;

  /* Cycle through modes and verify reversible return to VFO B */
  if (k6wp_cycle(&s) != K6_PANE_INBOX_TICKER) return 3;
  s.unread_count = 2;
  memcpy(s.sender, "W7AW", 5);
  if (k6wp_status_role(&s) != K6_COLOR_ACCENT) return 4;
  if (k6wp_format_line(&s, line, sizeof(line)) <= 0 ||
      strcmp(line, "INBOX 2 NEW W7AW") != 0) return 5;

  if (k6wp_cycle(&s) != K6_PANE_MINI_WF) return 6;
  s.peak_dbm = -72;
  if (k6wp_format_line(&s, line, sizeof(line)) <= 0 ||
      strcmp(line, "WF PEAK -72 dBm") != 0) return 7;

  if (k6wp_cycle(&s) != K6_PANE_MODEM_STATUS) return 8;
  memcpy(s.mode_name, "APRS-1200", 10);
  s.rx_active = 1;
  if (k6wp_status_role(&s) != K6_COLOR_RX_ACTIVE) return 9;
  if (k6wp_format_line(&s, line, sizeof(line)) <= 0 ||
      strcmp(line, "MODEM APRS-1200 RX") != 0) return 10;

  if (k6wp_cycle(&s) != K6_PANE_VFO_B) return 11;
  if (k6wp_set_mode(&s, 99u) == 0) return 12;
  return 0;
}
'''


def test_widget_pane_modes_and_formatting(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "wp.c"
    exe = tmp_path / "wp"
    src.write_text(C_SOURCE)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
         "-I", str(ROOT / "c/k6"), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stderr)
