"""UV-21 module catalog and real-image web emulator; no radio I/O."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
import flux_uv21_catalog as catalog
import flux_uv21_reference as ref

SOURCE = os.environ.get("FLUX_UV21_REFERENCE")


def test_separate_abi_catalog():
    modules = catalog.entries("uv21")
    assert [m["id"] for m in modules] == ["hello","apiprobe","rssimon"]
    assert catalog.manifest()["abi_version"] == 2
    assert all(not m["physical_tested"] for m in modules)
    assert all(m["rf_effect"] in ("read-only","receive-retune") for m in modules)
    with pytest.raises(ValueError):
        catalog.entries("k6-fd6818b")
    with pytest.raises(ValueError):
        catalog.compile_code(Path("/invalid"),"not-a-module")


def test_catalog_rejects_bad_manifest(monkeypatch, tmp_path):
    obj = catalog.manifest()
    obj["modules"].append({**obj["modules"][0]})
    p=tmp_path/"catalog.json"
    p.write_text(json.dumps(obj))
    monkeypatch.setattr(catalog,"CATALOG",p)
    with pytest.raises(ValueError,match="duplicate"):
        catalog.manifest()


@pytest.mark.skipif(not SOURCE,reason="set FLUX_UV21_REFERENCE for pinned C module compilation")
def test_module_stage_and_cli(tmp_path):
    receipt=catalog.stage(SOURCE,tmp_path/"uv21",ids=["hello","rssimon"])
    assert receipt["target"]=="uv21" and receipt["signed"] is False
    assert receipt["ready_for_radio"] is False
    assert {m["id"] for m in receipt["modules"]}=={"hello","rssimon"}
    assert all((tmp_path/"uv21"/m["code_file"]).stat().st_size==m["code_bytes"]
               for m in receipt["modules"])
    with pytest.raises(ValueError,match="empty"):
        catalog.stage(SOURCE,tmp_path/"uv21")
    with pytest.raises(ValueError):
        catalog.stage(SOURCE,tmp_path/"bad",ids=["k6/surf"])
    cli=subprocess.check_output([sys.executable,str(ROOT/"tools/flux.py"),
       "catalog","--target","uv21","list"],text=True,cwd=ROOT)
    assert len(json.loads(cli)["modules"])==3


def http(base,path,body=None):
    b=None if body is None else json.dumps(body).encode()
    req=Request(base+path,data=b,headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=5) as response:
        raw=response.read()
        if path == "/":
            return raw.decode()
        return json.loads(raw)


@pytest.mark.skipif(not SOURCE,reason="set FLUX_UV21_REFERENCE for pinned real-image emulator")
def test_uv21_web_catalog_runs_real_modules():
    result=ref.build(SOURCE)
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    cmd=[sys.executable,str(ROOT/"tools/flux_uv21_emulator.py"),
         "--source",str(SOURCE),"--image",result["image"],
         "--port",str(port)]
    p=subprocess.Popen(cmd,cwd=SOURCE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+25
        while True:
            if p.poll() is not None:
                raise AssertionError("emulator exited: "+p.stderr.read().decode()[-2000:])
            try:
                state=http(base,"/api/state")
                break
            except (OSError,URLError):
                if time.monotonic()>deadline:
                    raise AssertionError("emulator startup timeout")
                time.sleep(.1)
        assert state["error"] is None and state["running"]
        homepage=http(base,"/")
        assert "Flux UV-21 · native U2M catalog" in homepage
        assert "Flux RX VFO controls" in homepage
        assert "Type six digits" in homepage
        assert "RX AUDIO defaults OFF" in homepage
        assert "experimental AUTO" in homepage
        profile=http(base,"/api/flux/build")
        assert profile["image_bytes"]==result["flash_bytes"]
        assert profile["flashed"] is False
        assert [m["id"] for m in http(base,"/api/flux/catalog")["modules"]]==[
            "hello","apiprobe","rssimon"]
        with pytest.raises(HTTPError) as bad:
            http(base,"/api/flux/run-module",{"id":"k6/surf"})
        assert bad.value.code==400
        for module,ret in (("hello","00004829"),("apiprobe","00000055"),("rssimon","0000000a")):
            job=http(base,"/api/flux/run-module",{"id":module})
            # The catalog API must answer immediately even while the
            # emulated CPU thread holds the board lock for module loading.
            t0=time.monotonic()
            early=http(base,"/api/flux/job")
            assert early["id"]==job["id"]
            assert time.monotonic()-t0<3.0, "job status is blocked by emulator CPU lock"
            end=time.monotonic()+40
            while time.monotonic()<end:
                status=http(base,"/api/flux/job")
                if status["id"]==job["id"] and status["status"] in ("done","error"):
                    break
                time.sleep(.15)
            assert status["status"]=="done",status
            assert status["return_hex"]==ret
            assert "um end" in status["output"]
        assert http(base,"/api/state")["error"] is None
    finally:
        p.terminate()
        try:
            p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate(timeout=5)
