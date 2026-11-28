"""Deterministic guards for the offline API27 runtime-emulator harness.

Running a full board simulation is opt-in, using the paired image+ELF and
uv's local cached unicorn/numpy wheels; this suite tests fail-closed setup.
"""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_shared_api27_caps_probe import apply as patch_caps
from k6_shared_api27_c_loader_probe import preflight as c_preflight
from k6_shared_api27_probe_overlay import apply as patch_overlay
from k6_shared_api27_module_scenarios import SOURCES


def test_scenarios_are_source_controlled_and_tx_scoped_to_afsk(tmp_path):
    assert set(SOURCES)=={"host","kiss","api27","afsk","serialstress","afskburst"}
    for name,(source,level,return_code) in SOURCES.items():
        file=ROOT/"c/k6/mod"/source
        assert file.is_file(),name
        text=file.read_text()
        assert "K6_MODULE_LEVEL "+str(level) in text
        assert "K6_MODULE_NAME" in text
        if name not in ("afsk", "afskburst"):
            assert not any(x in text for x in ("tx_on(", "enter_tx(", "fsk_tx("))
        else:
            assert "api->tx_on(" in text and "api->tx_off()" in text
    if not shutil.which("clang"):
        pytest.skip("Clang not installed")
    for name in ("shared_kiss_probe.c", "api27_owner_probe.c",
                 "shared_afsk_probe.c", "shared_kiss_stress_probe.c",
                 "shared_afsk_burst_probe.c"):
        file=ROOT/"c/k6/mod"/name
        subprocess.run(["clang","--target=thumbv6m-none-eabi","-mcpu=cortex-m0",
                        "-mthumb","-ffreestanding","-O2","-Werror",
                        "-c",str(file),"-o",str(tmp_path/(name+".o"))],
                       check=True,timeout=25,capture_output=True)


def test_c_loader_overlay_refuses_unqualified_directories(tmp_path):
    with pytest.raises(ValueError, match="separate"):
        c_preflight(tmp_path/"aura-fd6818b-port")
    isolated=tmp_path/"aura-shared-stack-api27-copy-test"
    isolated.mkdir()
    with pytest.raises(ValueError,match="missing generated"):
        c_preflight(isolated)


def test_capability_overlay_exact_ceiling_idempotent(tmp_path):
    work=tmp_path/"aura-shared-stack-api27-copy-test"
    pager=work/"src/app/pager.rs"
    cps=work/"src/cps/mod.rs"
    cps.parent.mkdir(parents=True)
    pager.parent.mkdir(parents=True)
    pager.write_text('level: if cfg!(k6_packet_mailbox) { 27 } else 25')
    marker='// FLUX_CAP_RECORD_BEGIN\n'
    record="let mut d = [b'K', b'6', b'C', b'P', 2, 55, 25, 0, 0, 0];"
    cps.write_text(marker+record+"\n// FLUX_CAP_RECORD_END\n")
    patch_caps(work)
    assert ', 55, 27, 0' in cps.read_text()
    before=cps.read_text()
    patch_caps(work)
    assert cps.read_text()==before
    cps.write_text(cps.read_text().replace(', 55, 27, 0',', 55, 31, 0'))
    with pytest.raises(ValueError,match="unrelated API"):
        patch_caps(work)


def test_rust_api27_overlay_complete_second_run_is_noop(tmp_path):
    work=tmp_path/"aura-shared-api27-copy-test"
    pager=work/"src/app/pager.rs"
    main=work/"src/main.rs"
    lib=work/"lib/libsotto_k6.a"
    pager.parent.mkdir(parents=True)
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b'pretend-static-archive')
    main.write_text("k6_shared_probe_init")
    text=('pub stage_packet: unsafe extern \"C\" fn(u16,*const u8,u16)->i32;\n'
          '#[link_name = "K6_SHARED_RESIDENT"]\n'
          'unsafe extern "C" fn mod_mb_stage_packet() {}\n'
          'mb_dispatch_loopback_provider\n')
    pager.write_text(text)
    patch_overlay(work)
    assert pager.read_text()==text
