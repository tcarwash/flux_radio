"""Fail-closed linked API27 owner budget and isolated overlay tests."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_shared_api27_link_gate import verify_symbols, MAILBOX_CALLBACKS
from k6_shared_api27_probe_overlay import apply


def nm(extra=""):
    return (
        "20004798 000003d0 B K6_SHARED_RESIDENT\n"
        "20004b74 00000000 B __euninit\n"
        "20005ff0 00000000 A _stack_start\n"
        + "".join(f"08012340 00000020 t rust_pager_{f}\n" for f in MAILBOX_CALLBACKS)
        + extra
    )


LAYOUT = dict(arena_bytes=11776, ram0_free=356, stack_reservation=5244)


def test_accepts_one_linked_c_owner_and_all_six_rust_callbacks():
    result = verify_symbols(nm(), LAYOUT, 122016)
    assert result["allowed"]
    assert result["mailbox_owner_count"] == 1
    assert result["api27_callbacks"] == 6
    assert result["flash_free"] == 864
    assert not result["runtime_stack_qualified"]


@pytest.mark.parametrize("bad_nm, bad_layout, size", [
    (nm() + "20001000 000002c4 B _RustK6MB_BUS\n", LAYOUT, 122016),
    (nm().replace("000003d0", "000002c4"), LAYOUT, 122016),
    (nm().replace("K6_SHARED_RESIDENT", "NOT_OUR_OWNER"), LAYOUT, 122016),
    (nm().replace("mod_mb_take_rx", "missing_callback"), LAYOUT, 122016),
    (nm(), dict(LAYOUT, ram0_free=255), 122016),
    (nm(), dict(LAYOUT, stack_reservation=4095), 122016),
    (nm(), dict(LAYOUT, arena_bytes=11520), 122016),
    (nm(), LAYOUT, 122881),
])
def test_bad_ownership_or_budgets_fail_closed(bad_nm, bad_layout, size):
    with pytest.raises(ValueError):
        verify_symbols(bad_nm, bad_layout, size)


def test_overlay_refuses_nonisolated_firmware_tree(tmp_path):
    with pytest.raises(ValueError, match="isolated"):
        apply(tmp_path / "aura-fd6818b-port")
