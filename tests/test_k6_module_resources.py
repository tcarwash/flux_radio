"""Signed K6RS declarations and safe host memory preflights (no radio)."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from modem import k6mod
from k6_module_resources import (
    encode, decode, attach, check_fit, manifest_match, validate,
    requirements_from_source, TRAILER_BYTES, WORKSPACE_BYTES,
)
from k6_install import (InstallError, cmd_module_bundle, load_bundle,
                        validate_module_memory, sign, auto_marker)


def test_versioned_trailer_round_trip_and_strict_shape():
    r=dict(ram_scratch_bytes=1836,spi_workspace_bytes=0)
    code=b"native code"*7
    image=attach(code,r)
    assert image[:-16]==code
    assert image[-16:]==encode(r)
    assert decode(image)==r
    assert decode(code) is None
    with pytest.raises(ValueError,match="already"):
        attach(image,r)
    for tamper in (image[:-12]+b"\xff"+image[-11:],
                   image[:-6]+b"\xff"+image[-5:]):
        with pytest.raises(ValueError):
            decode(tamper)
    for bad in (-1,65536,True,"16"):
        with pytest.raises(ValueError):
            validate(dict(ram_scratch_bytes=bad,spi_workspace_bytes=0))
    with pytest.raises(ValueError):
        validate(dict(ram_scratch_bytes=2,spi_workspace_bytes=4081))


def test_surf_declares_actual_compiled_state():
    r=requirements_from_source(ROOT/"c/k6/mod/surf.c")
    assert r==dict(ram_scratch_bytes=1836,spi_workspace_bytes=0)
    assert TRAILER_BYTES==16 and WORKSPACE_BYTES==4080


def test_source_rejects_ambiguous_declarations(tmp_path):
    p=tmp_path/"bad.c"
    p.write_text("#define K6_MODULE_RAM_SCRATCH 4\n#define K6_MODULE_RAM_SCRATCH 8\n")
    with pytest.raises(ValueError,match="duplicate"):
        requirements_from_source(p)


def test_actual_surf_bundle_is_signed_and_preflighted(tmp_path):
    cmd_module_bundle(SimpleNamespace(source=str(ROOT/"c/k6/mod/surf.c"),
        id="org.blowfang.k6.surf",level=None,output=str(tmp_path)),log=lambda *_:None)
    bundle=load_bundle(str(tmp_path))
    e=bundle["library"][0]
    code=(tmp_path/"module.bin").read_bytes()
    r=e["resources"]
    assert decode(code)==r and r["ram_scratch_bytes"]==1836
    assert e["level"]==16
    assert k6mod.module_name(code)=="SURF"
    assert k6mod.bin_entry(code)==24
    assert check_fit(r,len(code),12800,automatic=True,api_level=27)>=1836
    with pytest.raises(ValueError,match="RAM scratch"):
        check_fit(r,len(code),11776,automatic=True,api_level=27)


def test_manifest_cannot_invent_or_downgrade_signed_claims():
    r=dict(ram_scratch_bytes=1024,spi_workspace_bytes=64)
    data=attach(b"nativecode"*3,r)
    with pytest.raises(ValueError,match="absent"):
        manifest_match({},data)
    with pytest.raises(ValueError,match="differ"):
        manifest_match(dict(resources=dict(ram_scratch_bytes=0,spi_workspace_bytes=64)),data)
    assert manifest_match(dict(resources=r),data)==r
    assert manifest_match({},b"legacy-code-without-trailer")==None


def test_install_memory_preflight_does_not_touch_radio(tmp_path):
    r=dict(ram_scratch_bytes=1836,spi_workspace_bytes=0)
    path=tmp_path/"code.bin"
    path.write_bytes(attach(b"ABC"*3200,r))
    e=dict(kind="module",level=16,id="org.test",path=str(path),resources=r,slot=None)
    class Fake:
        calls=0
        def capabilities(self):
            self.calls+=1
            return {"module_api_max":27}
    radio=Fake()
    validate_module_memory([e],{"arena":12800},radio)
    assert radio.calls==1
    with pytest.raises(InstallError,match="RAM scratch"):
        validate_module_memory([e],{"arena":11776},radio)
    radio.calls=0
    validate_module_memory([dict(kind="module",level=16,path=str(path))],
                           {"arena":12800},radio)
    assert radio.calls==0 # legacy path does not start a new capability query


def test_spi_workspace_requires_real_api32_even_with_plenty_of_flash():
    r=dict(ram_scratch_bytes=64,spi_workspace_bytes=256)
    with pytest.raises(ValueError,match="API 32"):
        check_fit(r,128,12800,api_level=27)
    with pytest.raises(ValueError,match="API 32"):
        check_fit(r,128,12800,api_level=None)
    assert check_fit(r,128,12800,api_level=32)>64


def test_auto_slot_identity_remains_last_and_signed_resource_in_code():
    r=dict(ram_scratch_bytes=64,spi_workspace_bytes=0)
    code=attach(b"\x70\x47"*20,r)
    e=dict(kind="module",slot=22,id="org.k6.test",code=code,level=16,_auto=True)
    image=sign(e,4,None)
    length=int.from_bytes(image[4:6],"little")
    assert image[-8-24:-8] == auto_marker(e["id"])
    assert decode(image[16+length-24-16:16+length-24]) == r
    assert k6mod.image_tag(None,image[:-8])==image[-8:]


def test_invalid_or_unowned_workspace_overlay_never_enabled_by_default():
    build=(ROOT/"firmware/k6-aura/build-fd6818b.sh").read_text()
    source=(ROOT/"firmware/k6-aura/spi-workspace.rs.inc").read_text()
    assert 'K6_SPI_WORKSPACE:-0' in build
    assert 'K6_SYSTEM_INSTALL:-0' in build
    assert '0x1ff000' in source
    assert 'WS_ERASES_BOOT >= 16' in source
    assert 'WS_USED = true' in source
    assert 'hdr != [0xffu8;16]' in source
    assert 'off != WS_WRITTEN as u32' in source
    assert 'read_bytes_checked' in source
    assert 'mod_workspace_close()' in source


def test_manifest_spi_requirements_cannot_downgrade_api_level():
    req=dict(ram_scratch_bytes=32,spi_workspace_bytes=64)
    code=attach(b"\x70\x47"*16,req)
    with pytest.raises(ValueError,match="API level 32"):
        manifest_match(dict(resources=req,level=16),code)
    assert manifest_match(dict(resources=req,level=32),code)==req


def test_compiled_api32_workspace_if_image_provided():
    import os
    image=os.environ.get("K6_SIM_WORKSPACE_IMAGE")
    if not image:
        pytest.skip("set K6_SIM_WORKSPACE_IMAGE to the qualified opt-in firmware")
    from k6_spi_workspace_fullboard import run_image
    for state in ("blank","occupied","hidden","recycle","auto"):
        result=run_image(Path(image),state=state)
        assert result["passed"] and not result["physical_hardware"] and not result["physical_rf"]
        if state in ("occupied","hidden"):
            assert result["spi_modified_bytes"]==0
