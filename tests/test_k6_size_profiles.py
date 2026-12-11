import json
from pathlib import Path
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

from k6_build_identity import image_build_id
from k6_capability_receipt import create, verify, write
from k6_feature_packs import resolve
from k6_pack_build import assemble
from k6_size_profiles import (
    BUILD_ENV,
    FLASH_LIMIT_BYTES,
    MODULE_API_MAX,
    PROFILE_ID,
    receipt_gates,
    validate,
)
from k6_pack_install import PackError, verify_pack
from modem import k6mod


SPEC = json.loads((ROOT / "config/k6-feature-packs.json").read_text())


def profile_plan():
    return resolve(SPEC, ["base", "scan", "designer"])


def test_profile_is_exactly_three_pack_and_no_iq():
    plan = profile_plan()
    result = validate(PROFILE_ID, plan, iq=False, theme="flux", tx_profile="ce")
    assert result["flash_limit_bytes"] == FLASH_LIMIT_BYTES
    assert result["module_api_max"] == MODULE_API_MAX
    assert BUILD_ENV["K6_SIZE_PROFILE"] == PROFILE_ID
    with pytest.raises(ValueError, match="exactly Base"):
        validate(PROFILE_ID, resolve(SPEC, ["base", "scan", "data"]), iq=False,
                 theme="flux", tx_profile="ce")
    with pytest.raises(ValueError, match="--no-iq"):
        validate(PROFILE_ID, plan, iq=True, theme="flux", tx_profile="ce")


def _firmware_fixture(path):
    note = (struct.pack("<III", 4, 8, 3) + b"GNU\0" +
            bytes.fromhex("0102030405060708"))
    path.write_bytes(b"\0" * 4 + note + b"\xff" * 4080)
    return path


def _system_page(build_id, page_id, functions):
    code = struct.pack("<HBB", 0x504B, page_id, functions) + bytes(24) + build_id
    return k6mod.image(code, 0, 1, None, level=1, lib=0, page=True, magic=b"K6S")


def test_profile_receipt_binds_exact_build_environment(tmp_path):
    image = _firmware_fixture(tmp_path / "firmware.bin")
    plan = profile_plan()
    gates = receipt_gates()
    receipt = create(image, plan, gates)
    assert receipt["service_gates"]["K6_SIZE_PROFILE"] == PROFILE_ID
    assert verify(receipt, image, plan, gates)
    changed = dict(gates, K6_PLUGIN_LTO="0")
    with pytest.raises(ValueError, match="does not match"):
        verify(receipt, image, plan, changed)


def test_profile_keeps_standard_module_api_ceiling(tmp_path):
    plan = profile_plan()
    image = tmp_path / "firmware.bin"
    image.write_bytes(b"firmware fixture")

    def build(name, source, folder):
        (folder / "module.bin").write_bytes(name.encode())
        (folder / "manifest.json").write_text(json.dumps({"library": [{
            "id": f"org.blowfang.k6.{name}", "file": "module.bin", "level": 24
        }]}))

    lock = assemble(plan, tmp_path / "profile", image, module_builder=build,
                    size_profile=PROFILE_ID, max_module_api=MODULE_API_MAX)
    assert lock["size_profile"] == PROFILE_ID
    assert {module["api_level"] for module in lock["modules"]} == {24}
    def too_new(name, source, folder):
        (folder / "module.bin").write_bytes(name.encode())
        (folder / "manifest.json").write_text(json.dumps({"library": [{
            "id": f"org.blowfang.k6.{name}", "file": "module.bin", "level": 25
        }]}))
    with pytest.raises(ValueError, match="unsupported API level"):
        assemble(plan, tmp_path / "too-new", image, module_builder=too_new,
                 size_profile=PROFILE_ID, max_module_api=MODULE_API_MAX)
    with pytest.raises(ValueError, match="unsupported API level"):
        assemble(plan, tmp_path / "standard-too-new", image, module_builder=too_new)


def test_profile_pack_receipt_and_artifacts_verify_but_remain_unattested(tmp_path, monkeypatch):
    plan = profile_plan()
    firmware = _firmware_fixture(tmp_path / "firmware.bin")
    build_id = bytes.fromhex(image_build_id(firmware.read_bytes()))
    channel = tmp_path / "channel-system.bin"
    settings = tmp_path / "settings-system.bin"
    channel.write_bytes(_system_page(build_id, 18, 2))
    settings.write_bytes(_system_page(build_id, 20, 1))

    def build(name, source, folder):
        (folder / "module.bin").write_bytes(name.encode())
        (folder / "manifest.json").write_text(json.dumps({"library": [{
            "id": f"org.blowfang.k6.{name}", "file": "module.bin", "level": 21
        }]}))

    output = tmp_path / "pack"
    lock = assemble(
        plan, output, firmware, module_builder=build, size_profile=PROFILE_ID,
        max_module_api=MODULE_API_MAX, packed=True, system_page=channel,
        system_pages=[settings],
    )
    lock["flash_budget"] = {
        "limit": FLASH_LIMIT_BYTES,
        "used": lock["firmware"]["bytes"],
        "pass": True,
    }
    (output / "pack.lock.json").write_text(json.dumps(lock, indent=2) + "\n")
    write(output / "firmware.receipt.json", output / "firmware.bin",
          plan, receipt_gates())

    verified = verify_pack(output, SPEC, require_attested=False)
    assert verified["size_profile"] == PROFILE_ID
    assert {module["api_level"] for module in verified["modules"]} == {21}
    with pytest.raises(PackError, match="attestation is not implemented"):
        verify_pack(output, SPEC)

    # Both the regular pack installer and starter installer share this gate.
    import k6_install
    from k6_pack_install import provision_artifacts, provision_pack
    monkeypatch.setattr(k6_install, "open_port", lambda *_: pytest.fail("unexpected physical port access"))
    with pytest.raises(PackError, match="not admitted for provisioning"):
        provision_artifacts(output, SPEC, None)
    for action in ("flash", "install", "flash-install", "preview"):
        with pytest.raises(PackError, match="not admitted for provisioning"):
            provision_pack(output, SPEC, "unopened", action=action)
