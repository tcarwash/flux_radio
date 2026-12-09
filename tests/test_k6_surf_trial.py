"""The B-chip SURF trial must be opt-in and preserve the old library."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import k6_surf_trial as trial


def test_cli_without_apply_never_opens_a_radio():
    r = subprocess.run([sys.executable, str(ROOT/"tools/k6_surf_trial.py")],
                       text=True, capture_output=True, timeout=25)
    assert r.returncode == 0, r.stderr
    assert "NO radio opened or written" in r.stdout
    assert "SURF FIX" in r.stdout
    assert "BLOCKED: image fits the loader" in r.stdout


def test_native_trial_code_same_surf_source_with_distinct_launcher_name():
    from modem import k6mod
    code, entry = trial.build_trial()
    assert k6mod.module_name(code) == "SURF FIX"
    assert entry == k6mod.bin_entry(code)
    assert len(code) == 9620
    assert len(code) + 24 < 11776
    assert trial.ALLOWED_TRIAL_SLOTS == (27, 28, 29, 30)
    image = k6mod.image(code, entry, 15, None, level=16, lib=27)
    assert image[:4] == b"K6M\x01"
    assert image[12] == 16 and image[13] == 1 and image[15] == 27
    assert len(k6mod.packets(image, 15, 64)) < 255
    assert image[-8:] == k6mod.image_tag(None, image[:-8])


@pytest.mark.parametrize("port,build,slot", [
    ("/dev/ttyACM1", "773cac6cbea9e419", 27),
    ("/dev/serial/by-id/usb-AIOC_All-In-One-Cable_2bbaa2ec-if04", "773cac6cbea9e419", 27),
    ("/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04", "0"*16, 31),
    ("/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04", "not-a-build-id", 27),
])
def test_reject_wrong_cable_radio_or_slot(port, build, slot):
    with pytest.raises(ValueError):
        trial.check_target(port, build, slot)


def test_backup_must_be_identity_bound_and_double_read(tmp_path):
    f = tmp_path / "full-spi-before-surf-restoration.bin"
    raw = bytes(trial.CHIP_BYTES)
    f.write_bytes(raw)
    receipt = {
        "radio": "K6 FD6818B", "cable_serial": "e6af84bd",
        "radio_build_id": "773cac6cbea9e419",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "calibration_second_pass_identical": True,
        "kul2_second_pass_identical": True,
        "radio_writes": False,
    }
    report = tmp_path / "full-spi-receipt.json"
    report.write_text(json.dumps(receipt))
    assert trial.verified_backup(f, "773cac6cbea9e419") == raw
    receipt["kul2_second_pass_identical"] = False
    report.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        trial.verified_backup(f, "773cac6cbea9e419")
    receipt["kul2_second_pass_identical"] = True
    receipt["cable_serial"] = "2bbaa2ec"
    report.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        trial.verified_backup(f, "773cac6cbea9e419")


def test_read_only_bank_parse_original_location_receipts():
    # Parse a native synthetic packed bank without borrowing local user's
    # backup. An invalid KUL2 header must not be treated as empty.
    from k6_user_store_migrate import locations
    with pytest.raises(ValueError):
        trial.original_objects(bytes(512*1024))
    with pytest.raises(ValueError):
        trial.original_objects(bytes(100))


def test_live_reference_budget_reserves_callback_stack_and_alignment():
    budget=trial.runtime_budget(9620)
    assert budget['image_aligned_bytes']==9644
    assert budget['scratch_bytes']==1092
    assert budget['state_bytes']==1500
    assert budget['peak_capacity']==0
    assert not budget['state_fits']
    with pytest.raises(ValueError,match='runtime scratch budget insufficient'):
        trial.require_runtime_budget(9620)
    # Exact state fit is not sufficient for a useful peak tracker.
    assert trial.runtime_budget(9212)['state_fits']
    assert not trial.runtime_budget(9212)['functional_budget_ok']
    assert trial.require_runtime_budget(9204)['peak_capacity']==1
    assert trial.runtime_budget(8188)['peak_capacity']==128
    assert trial.runtime_budget(8189)['peak_capacity']==127


def test_exact_trial_binary_reproduces_physical_scratch_failure():
    from test_k6_i2s import run, START
    code, entry=trial.build_trial()
    lcd={}
    ret, said, _, writes=run(START,code=(code,entry),level=16,lcd=lcd,
                             spare=trial.runtime_budget(len(code))['scratch_bytes'])
    assert ret==-4
    assert not lcd.get('frames')
    assert not said and not writes
