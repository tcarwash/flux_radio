"""Receive hardware boundary: fake non-BK driver plus compile admission.

Only the backend headers may contain RF register addresses or raw fd_read.
The common algorithms are tested with a deliberately unrelated fake radio
so a chip-specific operation cannot silently creep back into app logic.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_module_portable as portable

HAL_KERNELS=[
    ROOT/"c/common/flux_rxmap_core.h",
    ROOT/"c/common/flux_rf_limits_core.h",
]


def test_fake_radio_can_run_shared_rx_algorithms_without_any_register_api(tmp_path):
    cc=subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",
                       "-I"+str(ROOT),
                       str(ROOT/"tests/c/flux_rx_hal_contract_test.c"),
                       "-o",str(tmp_path/"rx_hal")],
                      text=True,capture_output=True)
    assert cc.returncode==0,(cc.stdout,cc.stderr)
    run=subprocess.run([str(tmp_path/"rx_hal")],text=True,
                       capture_output=True,timeout=5)
    assert run.returncode==0,(run.stdout,run.stderr)
    assert "K6 + UV-21 adapters passed" in run.stdout


@pytest.mark.parametrize("source",HAL_KERNELS)
def test_generic_acquisition_algorithms_depend_only_on_semantic_rx_hal(source):
    body=source.read_text()
    assert '#include "flux_rx_hal.h"' in body
    code=re.sub(r"/\*.*?\*/","",body,flags=re.S)
    for symbol in ["radio_api_t","fd_read","fd_write","KM_RSSI_DBM","GPIO",
                   "0x67","0x63","0x43","0x0c"]:
        assert symbol not in code,(source.name,symbol)


@pytest.mark.parametrize("module",list(portable.CATALOG))
def test_every_portable_module_has_explicit_semantic_hal_requirements(module):
    source=portable.MODULES[module]
    portable.validate_portable_source(source)
    src=source.read_text()
    assert "flux_module_rx.h" in src
    assert "flux_module_rx_bind" in src
    assert "flux_rx_hal_t" in src
    assert set(portable.CATALOG[module]["required_hal_services"]) <= portable.HAL_CAPS
    for target in portable.TARGETS:
        receipt=portable.admission(module,target)
        assert receipt["required_hal_services"]==portable.CATALOG[module]["required_hal_services"]
        assert receipt["hal_boundary_checked"] is True
        assert receipt["signed"] is False


@pytest.mark.parametrize("expr",[
    "a->fd_read(0x67);",
    "host->fd_write(0x30,0);",
    "a->tune(439500000,1);",
    "api->tx_on(1);",
    "#include \"../k6_mod.h\"",
    "#include \"../../c/backends/bk48xx_rx_backend.h\"",
    "KM_RSSI_DBM(0);",
    "GPIOB;",
    "volatile unsigned *ptr=(void*)0x40021000;",
])
def test_portable_catalog_fails_closed_on_hw_bypass(tmp_path,monkeypatch,expr):
    src=tmp_path/"rx_status.c"
    src.write_text("void test(void){"+expr+"}")
    with pytest.raises(ValueError,match="hardware boundary"):
        portable.validate_portable_source(src)
    monkeypatch.setitem(portable.MODULES,"rx_status",src)
    with pytest.raises(ValueError,match="hardware boundary"):
        portable.admission("rx_status","uv21-v006")


def test_capability_registry_is_checked_not_just_compiler_target(tmp_path,monkeypatch):
    import json
    original=json.loads(portable.TARGETS_PATH.read_text())
    for item in original["targets"]:
        if item["id"]=="uv21":
            item["rx_hal_services"].remove("noise-diagnostic")
    p=tmp_path/"targets.json"
    p.write_text(json.dumps(original))
    monkeypatch.setattr(portable,"TARGETS_PATH",p)
    with pytest.raises(ValueError,match="missing HAL.*noise-diagnostic"):
        portable.admission("rx_survey","uv21-v006")
    assert portable.admission("rx_status","uv21-v006")


def test_driver_register_constants_confined_to_chipset_backend():
    driver=(ROOT/"c/backends/bk48xx_rx_backend.h").read_text()
    assert all(v in driver for v in ("0x67","0x63","0x0c","0x43","0x00"))
    for module in portable.MODULES.values():
        body=module.read_text()
        assert not re.search(r"->\s*(?:fd_read|fd_write|tune)\s*\(",body)
    for module in ["rxmap","rflimits"]:
        body=(ROOT/"c/k6/mod"/(module+".c")).read_text()
        assert not re.search(r"->\s*fd_read\s*\(",body)
    # Old K6M1 and U2M2 signing/loader headers remain untouched.
    assert "RADIO_API_PREFIX_FIELDS" in (ROOT/"c/common/radio_api.h").read_text()
