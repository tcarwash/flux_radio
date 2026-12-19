"""End-to-end tests for FLUX-MODEMS multi-mode provider + unified sample_service."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from modem import k6mod  # noqa: E402
from test_k6_i2s import run as emu_run, need_clang  # noqa: E402


SRC = str(ROOT / "c/k6/mod/flux_modems.c")


@need_clang
def test_flux_modems_builds_pic_and_header():
    code, entry = k6mod.build(SRC)
    assert len(code) < 4096
    img = k6mod.image(code, entry, 1, None, level=27)
    assert b"FLUX-MODEMS" in img


@need_clang
def test_flux_modems_sample_service_target_admission():
    # K6B (0x4829) passes
    ret, said, _, _ = emu_run({0x00: 0x4829}, src=SRC, level=27)
    assert ret == 0, (ret, said)
    assert any("ready" in s for s in said)

    # Orange K6 (0x4819) passes
    ret, said, _, _ = emu_run({0x00: 0x4819}, src=SRC, level=27)
    assert ret == 0, (ret, said)

    # Unknown RFIC refuses fail-closed
    ret, _, _, _ = emu_run({0x00: 0x1234}, src=SRC, level=27)
    assert ret == -10


def test_flux_modems_end_to_end_mailbox_to_inbox(tmp_path):
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")
    prog = tmp_path / "e2e_flux_modems.c"
    exe = tmp_path / "e2e_flux_modems"
    prog.write_text(r'''
#include <stdint.h>
#include <string.h>
#include "k6_mod.h"
#include "mod/k6_mode_registry.h"
#include "mod/k6_rx_inbox_bridge.h"

k6ss_bus_t K6_SHARED_RESIDENT;
#include "mod/k6_native_inbox_host.c"

int main(void) {
  static const char pname[12] = "FLUX-MODEMS";
  uint8_t flags = 0;
  uint16_t maxp = 0;
  uint32_t gen = 0, sgen = 0;
  int nrc = -1;
  uint8_t out[K6MB_MAX_PAYLOAD];
  unsigned olen = 0;
  uint16_t omode = 0;
  k6sn_notice_t notice;

  /* 1. Mode registry discovers FLUX-MODEMS as 0x0201 TX|RX MTU 128 */
  if (k6mode_match_packet(KM_F_LIB, 27, 27, pname) != K6_MODE_FSK_1200) return 1;
  if (!k6mode_provider_caps(K6_MODE_FSK_1200, &flags, &maxp)) return 2;
  if (flags != (K6_MODE_PACKET_TX | K6_MODE_PACKET_RX) || maxp != 128u) return 3;

  /* 2. Host initializes shared resident, stages MFSK-16 sub-mode packet */
  if (k6ss_init(&K6_SHARED_RESIDENT, 0, 0) != 0) return 4;
  K6_SHARED_RESIDENT.packets.tnc_active = 1u;
  static const uint8_t pkt[] = "\x02" "AG7SU: 73 MFSK";
  if (k6mb_stage(&K6_SHARED_RESIDENT.packets, 100u,
                 K6_MODE_FSK_1200, K6MB_CAP_TX, pkt, sizeof(pkt) - 1u, 30000u, &sgen) != K6MB_OK)
    return 5;
  K6_SHARED_RESIDENT.packets.tnc_active = 0u;

  /* 3. Provider claims, strips 0x02 sub-mode prefix, bridges RX -> Inbox */
  if (k6mb_claim(&K6_SHARED_RESIDENT.packets, 200u, K6_MODE_FSK_1200,
                 (uint16_t)(K6MB_CAP_TX | K6MB_CAP_RX), sgen,
                 out, sizeof(out), &olen) != K6MB_OK)
    return 6;
  if (olen != sizeof(pkt) - 1u || out[0] != 0x02u) return 7;
  if (k6rx_bridge_packet(&K6_SHARED_RESIDENT, 210u, K6_MODE_FSK_1200,
                         out + 1u, olen - 1u, &gen, &nrc) != K6MB_OK)
    return 8;
  if (k6mb_complete(&K6_SHARED_RESIDENT.packets, sgen, K6MB_TX_SENT) != K6MB_OK)
    return 9;

  /* 4. Verify Native Inbox received AG7SU / "73 MFSK" and RX ring holds it */
  if (nrc != K6SN_OK || k6_inbox_status() != (1 | (1 << 8))) return 10;
  if (k6_inbox_copy(0, &notice) != 0) return 11;
  if (memcmp(notice.callsign, "AG7SU\0\0\0", 8) != 0) return 12;
  if (notice.length != 7u || memcmp(notice.text, "73 MFSK", 7) != 0) return 13;
  if (k6mb_rx_take(&K6_SHARED_RESIDENT.packets, out, sizeof(out), &omode, &olen) != K6MB_OK)
    return 14;
  if (omode != K6_MODE_FSK_1200 || olen != sizeof(pkt) - 2u) return 15;
  return 0;
}
''')
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
         "-Wno-unterminated-string-initialization",
         "-I", str(ROOT / "c/k6"), str(prog), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
