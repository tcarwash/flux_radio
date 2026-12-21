"""Three-target CardLink verification (k6-fd6818b, k6-fd6818, uv21).

Covers:
1. Cross-target flux_v1 bidirectional CardLink C suite (K6 <-> UV-21 Level 3,
   FIFO word-swap tolerance, lost-ACK recovery, KUL2/SPI card_store, RGB565 rows,
   and startup FSK probe on stub builds).
2. Position-independent (-fropi) module compilation and arena-fit checks for
   both cardlink.k6m (K6/Orange) and cardlink.u2m (UV-21).
3. Linked Cortex-M4 Unicorn emulator tests on UV-21:
   - uv21-generic (stub FSK) runs cardlink.u2m and fails closed at startup probe
     with 'NO CONFIG FSK IN FW' and zero TX register activity.
   - uv21-slim (FLUX_UV21_CONFIG_FSK=1, UM_LEVEL 3) exercises KUL2 card_store,
     card_count, card_read_slot, 'fs list' kind=card, RGB565 card rendering,
     band-lock refusal outside band, and guarded FSK RX + TX cleanup.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
UV21_REF_DEFAULT = Path("/storage5/dev/blowfang-uv21-reference-20261208")


def _uv21_ref() -> Path | None:
    env = os.environ.get("FLUX_UV21_REFERENCE")
    if env and Path(env).is_dir():
        return Path(env)
    if UV21_REF_DEFAULT.is_dir():
        return UV21_REF_DEFAULT
    return None


@pytest.mark.skipif(CC is None, reason="host C compiler required")
def test_cross_target_flux_v1_bidirectional_cardlink(tmp_path: Path):
    exe = tmp_path / "test_cross_target_cardlink_v1"
    subprocess.run(
        [
            CC,
            "-std=c99",
            "-Wall",
            "-Werror",
            "-I",
            str(ROOT),
            "-I",
            str(ROOT / "c/common"),
            str(ROOT / "tests/host_flux_v1/test_cross_target_cardlink_v1.c"),
            str(ROOT / "c/common/flux_v1_k6_shim.c"),
            str(ROOT / "radios/uv21-reference/flux_v1_uv21_shim.c"),
            str(ROOT / "c/k6/card_air.c"),
            str(ROOT / "c/k6/card_record.c"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
    assert "cross-target flux_v1 cardlink: all checks passed" in out


def test_k6m_and_u2m_cardlink_modules_build_and_fit_arenas(tmp_path: Path):
    import k6_install

    k6_out = tmp_path / "k6-cardlink"
    k6_install.cmd_module_bundle(
        SimpleNamespace(
            source=str(ROOT / "c/k6/mod/cardlink.c"),
            id="org.blowfang.k6.cardlink",
            level=None,
            output=str(k6_out),
        ),
        log=lambda *_: None,
    )
    manifest = json.loads((k6_out / "manifest.json").read_text())
    mod_file = k6_out / manifest["library"][0]["file"]
    k6m_bytes = mod_file.stat().st_size
    assert manifest["library"][0]["level"] == 24
    # Must leave >= 2800 B PXK6 + 480 B preview + 1040 B host callback stack inside 11,776 B arena.
    assert 11776 - k6m_bytes - 1040 >= 2800 + 480, f"cardlink.k6m too large: {k6m_bytes} B"

    ref = _uv21_ref()
    if ref is None:
        pytest.skip("UV-21 reference checkout not available")
    test_key = tmp_path / "synthetic-mod.key"
    test_key.write_text("00112233445566778899aabbccddeeff\n")
    test_serial = tmp_path / "synthetic-mod.serial"
    u2m_out = tmp_path / "cardlink.u2m"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "modem.uv21mod",
            "build",
            str(ROOT / "radios/uv21-reference/mod/cardlink_mod.c"),
            "--key-file",
            str(test_key),
            "--serial-file",
            str(test_serial),
            "-o",
            str(u2m_out),
        ],
        cwd=str(ref),
        check=True,
    )
    u2m_bytes = u2m_out.stat().st_size
    # Must leave >= 2800 B PXK6 scratch + 256 B RAM_MIN inside 12,288 B UV-21 arena.
    assert 12288 - u2m_bytes >= 2800 + 256, f"cardlink.u2m too large: {u2m_bytes} B"


def test_uv21_unicorn_cardlink_probe_and_level3_services(tmp_path: Path):
    ref = _uv21_ref()
    if ref is None:
        pytest.skip("UV-21 reference checkout not available")
    import flux_uv21_reference as uv
    from test_k6_cardlink_receiver import valid_record

    # 1. Generic UV-21 image (stubbed FSK) fails closed at startup FSK probe.
    generic = uv.build(ref, with_surf=True, with_explore=True, tx_band_lock=1)
    assert generic["flash_bytes"] <= 61440
    generic_bin = tmp_path / "generic.bin"
    generic_elf = tmp_path / "generic.elf"
    shutil.copyfile(generic["image"], generic_bin)
    shutil.copyfile(Path(generic["image"]).with_suffix(".elf"), generic_elf)

    # 2. Slim UV-21 image (FLUX_UV21_CONFIG_FSK=1, FCC band lock=1) exposes full Level 3.
    slim = uv.build(ref, with_surf=False, with_explore=False, tx_band_lock=1)
    assert slim["flash_bytes"] < 48000
    assert slim["ram_remaining_bytes"] >= 2048
    slim_bin = tmp_path / "slim.bin"
    slim_elf = tmp_path / "slim.elf"
    shutil.copyfile(slim["image"], slim_bin)
    shutil.copyfile(Path(slim["image"]).with_suffix(".elf"), slim_elf)

    probe_mod = tmp_path / "l3_probe.c"
    probe_mod.write_text(
        r"""
#include "uv21_mod.h"
typedef struct {
  RADIO_API_PREFIX_FIELDS;
  int (*front_end)(int step);
  void (*lcd_text)(unsigned line, const char *value);
  void (*lcd_bar)(unsigned line, uint32_t done, uint32_t total);
  int (*lcd_flush)(void);
  int (*key_poll)(void);
  int (*key_identity)(void);
  int (*lcd_rgb565_row)(unsigned x, unsigned y, const uint16_t *px, unsigned w);
  int (*tx_on)(uint32_t max_ms);
  void (*tx_off)(void);
  int (*fsk_configured)(uint32_t op, uint16_t *words, uint32_t n, uint32_t cfg);
  int (*card_count)(void);
  int (*card_read_slot)(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
  int (*card_store)(const uint8_t *record, uint32_t bytes);
} um3_t;

int um_main(const um_api_t *api1, uint8_t *ram, uint32_t ram_len) {
  const um3_t *api = (const um3_t *)api1;
  uint32_t n = 0;
  uint16_t row[8] = {0x07E0,0x07E0,0x07E0,0x07E0,0x001F,0x001F,0x001F,0x001F};
  if (api->level < 3 || ram_len < 3000) return -10;
  if (api->card_count() != 1) return -11;
  if (api->card_read_slot(0, ram, 2800, &n) != 0 || n < 20) return -12;
  /* Modify card_id to 0x2222? No, keep valid CRC record and store idempotently! */
  if (api->card_store(ram, n) != 0) return -13;
  if (api->lcd_rgb565_row(0, 60, row, 8) != 0) return -14;
  /* Out-of-band TX (405 MHz under FCC lock=1) MUST be refused! */
  api->tune(405000000u, 1);
  if (api->tx_on(500) == 0) { api->tx_off(); return -15; }
  /* In-band FSK RX probe (439.500 MHz) + stack words[8] poll + guarded TX lease & disarm check */
  uint16_t stack_words[8] = {0};
  api->tune(439500000u, 1);
  if (api->fsk_configured(0, 0, 8, (1200u | (78u << 16))) != 0) return -16;
  if (api->fsk_configured(1, stack_words, 8, (1200u | (78u << 16))) < 0) return -19;
  if (api->fsk_configured(3, 0, 0, 0) != 0) return -17;
  if (api->tx_on(500) != 0) return -18;
  api->tx_off();
  api->say("UV21_L3_OK");
  return (int)n;
}
"""
    )

    rec = valid_record()
    rec_file = tmp_path / "card.pxk6"
    rec_file.write_bytes(rec)

    runner = r"""
import pathlib, subprocess, sys
from modem import uv21mod, picmod
from sim.uv21 import board
from test_uv21_mod import send, upload
from test_uv21_surf import until
sys.path.insert(0, sys.argv[6])
from flux_uv21_library import build_bank

generic_bin, slim_bin, cardlink_src, probe_src, rec_path = map(pathlib.Path, sys.argv[1:6])
rec = rec_path.read_bytes()

def load_syms(bin_path):
    return {
        v[2]: int(v[0], 16)
        for line in subprocess.check_output(["llvm-nm", str(bin_path.with_suffix(".elf"))], text=True).splitlines()
        if len(v := line.split()) == 3
    }

# A) Generic image runs real cardlink_mod.c and reports NO CONFIG FSK IN FW, zero TX!
g_syms = load_syms(generic_bin)
gb = board.UV21Board(picmod.key_image(generic_bin.read_bytes(), board.KEY), g_syms)
assert "boot done" in gb.run(until="boot done", limit=300000000)
assert until(gb, "flux home", 5)[0]
cl_code = uv21mod.build(str(cardlink_src))
ret, out = upload(gb, board.signed(cl_code))
assert ret == -1 or (ret & 0xFFFFFFFF) == 0xFFFFFFFF, (ret, out[-600:])
assert "NO CONFIG FSK IN FW" in out, out[-600:]
assert all(v == 0x22 for r, v in gb.tx_watch if r == 0x36)

# B) Slim image with KUL2 PXK6 card at ID 224 (0xE0): fs list kind=card + Level 3 services!
s_syms = load_syms(slim_bin)
sb = board.UV21Board(picmod.key_image(slim_bin.read_bytes(), board.KEY), s_syms)
bank, _ = build_bank({224: rec})
sb.nor_mem[0x160000:0x1E0000] = bank
assert "boot done" in sb.run(until="boot done", limit=300000000)
assert until(sb, "flux home", 5)[0]
got, lout = send(sb, "fs list", r"fs list count=\d+", 5)
assert got == "fs list count=1", lout
assert "id=e0" in lout and "kind=card" in lout, lout

pr_code = uv21mod.build(str(probe_src))
pret, pout = upload(sb, board.signed(pr_code))
assert pret == len(rec), (pret, pout[-800:])
assert "UV21_L3_OK" in pout, pout[-800:]
assert sb.lfb[60][0] == 0x07E0 and sb.lfb[60][4] == 0x001F
# Final RF state after module exit MUST be PA off (REG_36 == 0x0022) and GPIO2/3 low!
assert [v for r, v in sb.tx_watch if r == 0x36][-1] == 0x0022
assert not sb.pins.out(board.B, 2)
"""
    subprocess.run(
        [
            sys.executable,
            "-c",
            runner,
            str(generic_bin),
            str(slim_bin),
            str(ROOT / "radios/uv21-reference/mod/cardlink_mod.c"),
            str(probe_mod),
            str(rec_file),
            str(ROOT / "tools"),
        ],
        cwd=str(ref),
        check=True,
        timeout=180,
    )
