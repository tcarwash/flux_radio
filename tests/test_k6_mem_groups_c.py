"""Python <-> C99 binary parity tests for Memory Categories (K6CG v1)."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from sim.k6emu.memory_groups import Directory, Membership, fingerprint
from k6_user_object_ids import INBOX_OBJECT_ID, MEM_GROUPS_OBJECT_ID


C_HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "user_object_ids.h"
#include "k6_mem_groups.h"

_Static_assert(KU_OBJECT_INBOX == 240u, "inbox id");
_Static_assert(KU_OBJECT_MEM_GROUPS == 241u, "mem groups id");

static uint32_t test_crc_cb(uint16_t slot, void *ctx) {
  const uint32_t *table = (const uint32_t *)ctx;
  return table[slot];
}

int main(void) {
  uint8_t blob[1024];
  size_t len = fread(blob, 1, sizeof(blob), stdin);
  unsigned ng = 0, nm = 0, off = 0;
  char name[16];
  uint32_t crcs[1000];
  unsigned i;
  for (i = 0; i < 1000; i++) crcs[i] = 0;

  if (k6mg_validate_blob(blob, (unsigned)len, &ng, &nm, &off) != 0) return 1;
  if (ng != 2u || nm != 3u) return 2;

  if (k6mg_group_name(blob, (unsigned)len, 1u, name, sizeof(name)) != 9 ||
      strcmp(name, "REPEATERS") != 0) return 3;
  if (k6mg_group_name(blob, (unsigned)len, 2u, name, sizeof(name)) != 7 ||
      strcmp(name, "SIMPLEX") != 0) return 4;

  /* Provide matching CRCs for slots 5 and 20; mismatch for slot 12 */
  crcs[5] = k6mg_le32(blob + off + 0 * K6MG_ENTRY_BYTES + 3);
  crcs[12] = 0xDEADBEEFu;
  crcs[20] = k6mg_le32(blob + off + 2 * K6MG_ENTRY_BYTES + 3);

  if (k6mg_slot_group(blob, (unsigned)len, 5u, crcs[5]) != 1u) return 5;
  if (k6mg_slot_group(blob, (unsigned)len, 12u, crcs[12]) != 0u) return 6;
  if (k6mg_slot_group(blob, (unsigned)len, 20u, crcs[20]) != 1u) return 7;

  /* Stepping forward/backward in group 1 skips mismatched slot 12 */
  if (k6mg_step_in_group(blob, (unsigned)len, 1u, 5, 1, test_crc_cb, crcs) != 20) return 8;
  if (k6mg_step_in_group(blob, (unsigned)len, 1u, 20, 1, test_crc_cb, crcs) != 5) return 9;
  if (k6mg_step_in_group(blob, (unsigned)len, 1u, 20, -1, test_crc_cb, crcs) != 5) return 10;

  /* Corrupt CRC fails closed */
  blob[len - 1] ^= 0x01u;
  if (k6mg_validate_blob(blob, (unsigned)len, &ng, &nm, &off) == 0) return 11;
  return 0;
}
'''


def test_memory_groups_python_c_parity(tmp_path):
    assert INBOX_OBJECT_ID == 240
    assert MEM_GROUPS_OBJECT_ID == 241
    if shutil.which("cc") is None:
        pytest.skip("host C compiler unavailable")

    rec5 = b"REPEATER_05".ljust(32, b"\x00")
    rec12 = b"SIMPLEX_12".ljust(32, b"\x00")
    rec20 = b"REPEATER_20".ljust(32, b"\x00")
    directory = Directory(
        groups=("REPEATERS", "SIMPLEX"),
        members=(
            Membership(slot=5, group_id=1, crc32=fingerprint(rec5)),
            Membership(slot=12, group_id=2, crc32=fingerprint(rec12)),
            Membership(slot=20, group_id=1, crc32=fingerprint(rec20)),
        ),
    )
    blob = directory.encode()

    src = tmp_path / "mg.c"
    exe = tmp_path / "mg"
    src.write_text(C_HARNESS)
    build = subprocess.run(
        ["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
         "-I", str(ROOT / "c/k6"), "-I", str(ROOT / "c/k6/mod"),
         str(src), "-o", str(exe)],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], input=blob, capture_output=True, timeout=10)
    assert run.returncode == 0, (run.returncode, run.stderr)
