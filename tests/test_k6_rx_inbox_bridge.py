"""Tests for the host-owned decoded modem RX -> Native Inbox bridge."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]
INC = ROOT / "c/k6/mod"

SOURCE = r'''
#include <stdint.h>
#include <string.h>
#include "k6_rx_inbox_bridge.h"

k6ss_bus_t K6_SHARED_RESIDENT;
#include "k6_native_inbox_host.c"

static unsigned encode_ax25_ui(uint8_t *out, const char *dest, const char *src,
                               uint8_t src_ssid, const char *digi,
                               const uint8_t *info, unsigned info_len) {
  unsigned pos = 0;
  unsigned i;
  for (i = 0; i < 6; i++) {
    uint8_t c = (i < strlen(dest)) ? (uint8_t)dest[i] : (uint8_t)' ';
    out[pos++] = (uint8_t)(c << 1);
  }
  out[pos++] = 0x60u;
  for (i = 0; i < 6; i++) {
    uint8_t c = (i < strlen(src)) ? (uint8_t)src[i] : (uint8_t)' ';
    out[pos++] = (uint8_t)(c << 1);
  }
  out[pos++] = (uint8_t)(0x60u | ((src_ssid & 0x0Fu) << 1) | (digi ? 0x00u : 0x01u));
  if (digi) {
    for (i = 0; i < 6; i++) {
      uint8_t c = (i < strlen(digi)) ? (uint8_t)digi[i] : (uint8_t)' ';
      out[pos++] = (uint8_t)(c << 1);
    }
    out[pos++] = 0x61u;
  }
  out[pos++] = 0x03u;
  out[pos++] = 0xF0u;
  memcpy(out + pos, info, info_len);
  return pos + info_len;
}

int main(void) {
  uint8_t frame[128];
  unsigned flen;
  uint32_t gen = 0;
  int nrc = -1;
  k6sn_notice_t notice;

  if (k6ss_init(&K6_SHARED_RESIDENT, 0, 0) != 0) return 1;

  /* 1. Valid APRS-1200 UI frame with SSID and digipeater -> populates Inbox */
  static const uint8_t info1[] = "  :AG7SU    :CQ POTA 73\r\n";
  flen = encode_ax25_ui(frame, "APRS", "K7XYZ", 9, "WIDE1", info1, sizeof(info1) - 1u);
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1000u, 1u, frame, flen, &gen, &nrc) != K6MB_OK)
    return 2;
  if (nrc != K6SN_OK || gen == 0) return 3;
  if (k6_inbox_status() != (1 | (1 << 8))) return 4;
  if (k6_inbox_copy(0, &notice) != 0) return 5;
  if (notice.kind != K6SN_INBOX || notice.source != 1u || notice.unread != 1u) return 6;
  if (memcmp(notice.callsign, "K7XYZ\0\0\0", 8) != 0) return 7;
  if (notice.length != 18u || memcmp(notice.text, ":AG7SU :CQ POTA 73", 18) != 0) return 8;

  /* 2. Binary/non-ASCII payload on APRS mode -> enters RX ring, no Inbox row */
  static const uint8_t bin_info[] = {0x01u, 0xFFu, 0x00u, 0x42u};
  flen = encode_ax25_ui(frame, "APRS", "N0CALL", 0, 0, bin_info, sizeof(bin_info));
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1100u, 1u, frame, flen, &gen, &nrc) != K6MB_OK)
    return 9;
  if (nrc == K6SN_OK || k6_inbox_status() != (1 | (1 << 8))) return 10;

  /* 3. Unknown numeric mode -> enters RX ring, no Inbox row */
  static const uint8_t raw[] = "HELLO";
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1200u, 0x0099u, raw, 5u, &gen, &nrc) != K6MB_OK)
    return 11;
  if (nrc == K6SN_OK || k6_inbox_status() != (1 | (1 << 8))) return 12;

  /* 4. Malformed short frame -> enters RX ring without crashing or Inbox row */
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1300u, 1u, raw, 3u, &gen, &nrc) != K6MB_OK)
    return 13;
  if (nrc == K6SN_OK || k6_inbox_status() != (1 | (1 << 8))) return 14;

  /* Drain the 4-entry RX ring before testing additional modes */
  {
    uint16_t mid = 0;
    unsigned rlen = 0;
    uint8_t rbuf[K6MB_MAX_PAYLOAD];
    while (k6mb_rx_take(&K6_SHARED_RESIDENT.packets, rbuf, sizeof(rbuf), &mid, &rlen) == K6MB_OK) {}
  }

  /* 5. Registered text mode (MFSK-16 = 0x0203) with CALLSIGN: prefix -> Inbox */
  static const uint8_t mfsk_msg[] = "AG7SU: 73 via MFSK-16";
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1400u, K6_MODE_MFSK_16,
                         mfsk_msg, sizeof(mfsk_msg) - 1u, &gen, &nrc) != K6MB_OK)
    return 15;
  if (nrc != K6SN_OK || k6_inbox_status() != (2 | (2 << 8))) return 16;
  if (k6_inbox_copy(1, &notice) != 0) return 17;
  if (notice.source != K6_MODE_MFSK_16) return 18;
  if (memcmp(notice.callsign, "AG7SU\0\0\0", 8) != 0) return 19;
  if (notice.length != 14u || memcmp(notice.text, "73 via MFSK-16", 14) != 0) return 20;

  /* 6. Registered text mode (PIGFSK = 0x0202) binary payload -> RX ring only */
  static const uint8_t bin_pig[] = {0x48u, 0x49u, 0x00u, 0xFFu};
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 1500u, K6_MODE_PIGFSK,
                         bin_pig, sizeof(bin_pig), &gen, &nrc) != K6MB_OK)
    return 21;
  if (nrc == K6SN_OK || k6_inbox_status() != (2 | (2 << 8))) return 22;

  return 0;
}
'''

def test_rx_inbox_bridge_aprs_and_guards(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "rx_bridge.c"
    exe = tmp_path / "rx_bridge"
    src.write_text(SOURCE)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(INC), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)


RESIDENT_SOURCE = r'''
#include <stdint.h>
#include <string.h>
#include "k6_shared_resident_probe.c"
#include "k6_native_inbox_host.c"

int main(void) {
  static const uint8_t aprs_frame[] = {
    'A'<<1,'P'<<1,'R'<<1,'S'<<1,' '<<1,' '<<1,0x60u,
    'W'<<1,'7'<<1,'A'<<1,'W'<<1,' '<<1,' '<<1,0x61u,
    0x03u, 0xF0u,
    'H','I',' ','F','R','O','M',' ','R','F'
  };
  static const uint8_t bin_frame[] = {0x00u, 0xFFu, 0x12u};
  k6sn_notice_t notice;

  if (k6_shared_probe_init() != 0) return 1;
  if (k6_shared_notice_radio_frame_payload(1u, 11u, aprs_frame, sizeof(aprs_frame)) != K6SN_OK)
    return 2;
  if (k6_inbox_status() != (1 | (1 << 8))) return 3;
  if (k6_inbox_copy(0, &notice) != 0) return 4;
  if (notice.kind != K6SN_INBOX || memcmp(notice.callsign, "W7AW\0\0\0\0", 8) != 0) return 5;
  if (notice.length != 10u || memcmp(notice.text, "HI FROM RF", 10) != 0) return 6;

  if (k6_shared_notice_radio_frame_payload(0x200u, 12u, bin_frame, sizeof(bin_frame)) != K6SN_OK)
    return 7;
  if (k6_inbox_status() != (2 | (2 << 8))) return 8;
  if (k6_inbox_copy(1, &notice) != 0) return 9;
  if (notice.kind != K6SN_MODEM || memcmp(notice.text, "RX FRAME", 8) != 0) return 10;
  return 0;
}
'''


def test_resident_probe_payload_bridge_and_fallback(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    src = tmp_path / "resident_bridge.c"
    exe = tmp_path / "resident_bridge"
    src.write_text(RESIDENT_SOURCE)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(INC), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)


def test_sotto_callsign_and_vfo_last_callsign_helper(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    harness = r"""
#include <string.h>
#include "k6_shared_resident_probe.c"
#include "k6_shared_vfo_readout.c"
#include "k6_native_inbox_host.c"

int main(void) {
  uint8_t cs[8];
  const uint8_t msg[] = "AG7SU: Voice call";
  const uint8_t bin[] = {0x01, 0x02, 0x03};
  if (k6_shared_probe_init() != 0) return 1;
  if (k6_shared_vfo_last_callsign(cs, sizeof cs) != 0) return 2;
  if (k6_shared_notice_radio_frame_payload(K6_MODE_SOTTO, 10u, msg, (unsigned)(sizeof msg - 1)) != K6SN_OK) return 3;
  if (k6_shared_vfo_unread() != 1u) return 4;
  memset(cs, 0, sizeof cs);
  if (k6_shared_vfo_last_callsign(cs, sizeof cs) != 5u) return 5;
  if (memcmp(cs, "AG7SU", 5) != 0) return 6;
  if (k6_shared_notice_radio_frame_payload(K6_MODE_SOTTO, 11u, bin, sizeof bin) != K6SN_OK) return 7;
  /* Matches k6_latest_radio_notice() / Widget Pane: newer callsign-less RX FRAME clears top-bar callsign */
  if (k6_shared_vfo_last_callsign(cs, sizeof cs) != 0u) return 8;
  return 0;
}
"""
    src = tmp_path / "sotto_cs.c"
    exe = tmp_path / "sotto_cs"
    src.write_text(harness)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(INC), str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
