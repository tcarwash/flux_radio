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


HOST_PANE_C = r'''
#include <stdint.h>
#include <string.h>
#include "k6_shared_services.h"

extern k6ss_bus_t K6_SHARED_RESIDENT;
unsigned k6_widget_pane_mode(void);
unsigned k6_widget_pane_cycle(void);
int k6_widget_pane_format(unsigned rx_active, unsigned tx_active,
                          int peak_dbm, char *out, unsigned out_cap);
int k6_widget_pane_preview(char *out, unsigned out_cap);
void k6_inbox_record_rx_freq(uint32_t hz);
uint32_t k6_inbox_notice_freq(unsigned index);
int k6_inbox_bridge_rx(uint32_t now_ms, uint16_t mode_id,
                       const uint8_t *frame, unsigned len);

int main(void) {
  char line[32], prev[32];
  const uint8_t pkt[] = "AG7SU:CQ PIGFSK";

  k6ss_init(&K6_SHARED_RESIDENT, 0u, 15u);
  if (k6_widget_pane_mode() != 0u) return 1;

  /* Cycle to MODEM with no notices -> MODEM READY, empty preview */
  k6_widget_pane_cycle(); /* 1: INBOX */
  k6_widget_pane_cycle(); /* 2: MINI_WF */
  if (k6_widget_pane_cycle() != 3u) return 2;
  if (k6_widget_pane_format(0u, 0u, -90, line, sizeof(line)) <= 0 ||
      strcmp(line, "MODEM READY") != 0) return 3;
  if (k6_widget_pane_preview(prev, sizeof(prev)) != 0) return 4;

  /* Bridge a PIGFSK radio message and record RX frequency */
  if (k6_inbox_bridge_rx(1000u, 0x0202u, pkt, sizeof(pkt) - 1u) != 0) return 5;
  k6_inbox_record_rx_freq(145050000u);
  if (k6_inbox_notice_freq(0u) != 145050000u) return 6;
  /* Out-of-band frequencies are ignored */
  k6_inbox_record_rx_freq(50000000u);
  if (k6_inbox_notice_freq(0u) != 145050000u) return 7;

  /* Live MODEM pane shows PIGFSK + RX state and sender:message preview */
  if (k6_widget_pane_format(1u, 0u, -70, line, sizeof(line)) <= 0 ||
      strcmp(line, "MODEM PIGFSK RX") != 0) return 8;
  if (k6_widget_pane_preview(prev, sizeof(prev)) <= 0 ||
      strcmp(prev, "AG7SU: CQ PIGFSK") != 0) return 9;

  /* Cycle to INBOX pane -> shows unread count + callsign + preview */
  k6_widget_pane_cycle(); /* 0: VFO_B */
  if (k6_widget_pane_cycle() != 1u) return 10;
  if (k6_widget_pane_format(0u, 0u, -70, line, sizeof(line)) <= 0 ||
      strcmp(line, "INBOX 1 NEW AG7SU") != 0) return 11;
  return 0;
}
'''


def test_live_host_widget_pane_preview_and_rx_freq(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "host_wp.c"
    exe = tmp_path / "host_wp"
    src.write_text(HOST_PANE_C)
    build = subprocess.run(
        [
            "cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
            "-I", str(ROOT / "c/k6"), "-I", str(ROOT / "c/k6/mod"),
            str(src),
            str(ROOT / "c/k6/mod/k6_native_inbox_host.c"),
            str(ROOT / "c/k6/mod/k6_shared_resident_probe.c"),
            "-o", str(exe),
        ],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stderr)
