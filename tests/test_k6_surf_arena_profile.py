"""SURF must fit *after* the firmware's LCD host-stack reserve.

The old SURF unit emulation handed it a full remaining arena and failed to
model 1,040 bytes used by firmware LCD callbacks; the real 9.6 KiB module
returned -4 before first display. Keep the Scan-only arena budget guarded.
"""
from __future__ import annotations
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_pack_build import surf_arena_enabled
from k6_feature_packs import resolve
from modem import k6mod

AURA=ROOT/"firmware/k6-aura"
MOD=ROOT/"c/k6/mod/surf.c"
LCD_STACK=1040
OLD_ARENA=11776
SCAN_ARENA=12800
HEADER_TAG=24

def overlay():
    p=AURA/"apply-surf-arena.py"
    spec=importlib.util.spec_from_file_location("surf_arena_overlay",p)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def test_scan_profile_only_and_builder_guard():
    import json
    spec=json.loads((ROOT/"config/k6-feature-packs.json").read_text())
    for packs in (["base"],["designer"],["data"]):
        assert not surf_arena_enabled(resolve(spec,packs))
    for packs in (["scan"],["base","designer","scan","data"]):
        assert surf_arena_enabled(resolve(spec,packs))
    shell=(AURA/"build-fd6818b.sh").read_text()
    assert 'K6_SURF_ARENA requires Scan and K6_RAM0=stack' in shell
    assert 'PACK_CFG="$PACK_CFG --cfg k6_surf_arena"' in shell
    assert 'python3 "$HERE/apply-surf-arena.py"' in shell

def test_generated_surf_arena_overlay_is_idempotent(tmp_path):
    m=overlay()
    dest=tmp_path/"arena.rs"
    dest.write_text(m.BEFORE+"\n")
    assert m.apply(dest) is True
    assert m.apply(dest) is False
    assert dest.read_text()==m.AFTER+"\n"
    assert 'k6_ram0_stack,k6_surf_arena' in dest.read_text()
    dest.write_text(m.BEFORE.replace("11776","11520"))
    with pytest.raises(ValueError,match="Unknown or duplicated"):
        m.apply(dest)

def test_production_surf_fits_only_expanded_scan_arena():
    if shutil.which("clang") is None:
        pytest.skip("clang required for C structure layout")
    cmd=[
        "clang","--target=thumbv6m-none-eabi","-mcpu=cortex-m0",
        "-mthumb","-I",str(ROOT/"c/k6"),
        "-Xclang","-fdump-record-layouts","-fsyntax-only",str(MOD)
    ]
    result=subprocess.run(cmd,capture_output=True,text=True,check=True,timeout=30)
    layout=result.stdout
    match=re.search(r"\| sf_t\n(.*?\| \[sizeof=(\d+), align=(\d+)\])",layout,re.S)
    assert match, "Cannot verify SURF's exact cross-compiled state size"
    size=int(match.group(2))
    assert int(match.group(3))==4
    code,entry=k6mod.build(str(MOD))
    assert k6mod.module_name(code)=="SURF" and entry==24
    previous_scratch=OLD_ARENA-(len(code)+HEADER_TAG)-LCD_STACK
    new_scratch=SCAN_ARENA-(len(code)+HEADER_TAG)-LCD_STACK
    assert previous_scratch < size <= new_scratch, (len(code),size,previous_scratch,new_scratch)
    assert size==1836 and len(code)==9690  # +54 B: cable (remote) keys; +20 B: held UP/DOWN speeds up
    assert new_scratch==2046

def test_shared_owner_budget_keeps_4096_main_stack_minimum():
    from k6_shared_api27_link_gate import verify_symbols, MAILBOX_CALLBACKS
    nm=("20004a00 000003d0 B K6_SHARED_RESIDENT\n"
        "20004f10 00000000 B __euninit\n"
        "20005ff0 00000000 A _stack_start\n"
        + "".join(f"08010000 00000020 t rust_{s}\n" for s in MAILBOX_CALLBACKS))
    layout=dict(arena_bytes=SCAN_ARENA,ram0_free=352,stack_reservation=4320)
    result=verify_symbols(nm,layout,122004)
    assert result["allowed"] and result["flash_free"]==876
    with pytest.raises(ValueError,match="stack"):
        verify_symbols(nm,dict(layout,stack_reservation=4095),122004)
    with pytest.raises(ValueError,match="arena"):
        verify_symbols(nm,dict(layout,arena_bytes=12928),122004)

def test_compiled_real_surf_first_draw_if_exact_image_supplied():
    image=os.environ.get("K6_SIM_SURF_IMAGE")
    module=os.environ.get("K6_SIM_SURF_MODULE")
    if not image or not module:
        pytest.skip("set K6_SIM_SURF_IMAGE and K6_SIM_SURF_MODULE for compiled emulation")
    from k6_surf_launch_fullboard import exercise
    result=exercise(Path(image),Path(module))
    assert result["passed"] and result["surf_initial_draw"]
    # A signed K6RS trailer adds 16 B to the *packaged* module only.
    # The raw linked SURF source remains its original 9616-byte code.
    assert result["module_code_bytes"] in (9616, 9632)
    assert result["virtual_spi_unchanged"] and not result["rf_tx"]

def test_pack_builder_refuses_surf_that_cannot_launch(tmp_path):
    from k6_pack_build import validate_surf_pack_arena, surf_scratch_bytes
    folder=tmp_path/"modules/surf"
    folder.mkdir(parents=True)
    (folder/"module.bin").write_bytes(b"S"*9616)
    modules=[{"name":"surf","path":"modules/surf/module.bin"}]
    assert surf_scratch_bytes(11776,9616)==1096
    assert surf_scratch_bytes(12800,9616)==2120
    with pytest.raises(ValueError,match="cannot launch"):
        validate_surf_pack_arena({"arena_bytes":11776},modules,tmp_path)
    validate_surf_pack_arena({"arena_bytes":12800},modules,tmp_path)
    # A future, larger SURF is not silently packaged with an unusable image.
    (folder/"module.bin").write_bytes(b"S"*10000)
    with pytest.raises(ValueError,match="cannot launch"):
        validate_surf_pack_arena({"arena_bytes":12800},modules,tmp_path)
