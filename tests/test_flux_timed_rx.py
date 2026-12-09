"""Source-neutral timed capture and native CW decoder capability admission.

Explicitly NOT an assertion that UV-21 records PCM, IF or tone-gate
samples. The UV21 module executable here runs only a synthetic codec
self-test, never a waveform capture or a transmit action.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_module_portable as module_tool
PROBE=ROOT/"tests/c/flux_cwid_module_probe.c"


def test_timebase_format_and_gap_semantics_in_native_c(tmp_path):
    src=ROOT/"tests/c/flux_timed_rx_contract_test.c"
    binary=tmp_path/"timed_check"
    build=subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",
                          "-I"+str(ROOT),str(src),"-o",str(binary)],
                          capture_output=True,text=True)
    assert build.returncode==0,build.stderr
    run=subprocess.run([str(binary)],capture_output=True,text=True,timeout=4)
    assert run.returncode==0,run.stderr
    assert "format, wrap, drop, clock" in run.stdout


def test_target_capabilities_fail_closed_without_uv21_samples(monkeypatch):
    registries=json.loads(module_tool.TARGETS_PATH.read_text())
    by={item["id"]:item for item in registries["targets"]}
    assert by["k6-fd6818b"]["timed_rx_services"]==["tone-gate-poll"]
    assert by["k6-fd6818"]["timed_rx_services"]==[]
    assert by["uv21"]["timed_rx_services"]==[]
    assert by["uv380"]["timed_rx_services"]==[]
    assert not any("pcm" in x or "if" in x for t in registries["targets"]
                   for x in t.get("timed_rx_services",[]))
    uv=module_tool.admission("rx_status","uv21-v006")
    assert uv["available_timed_rx_services"]==[]
    assert uv["required_timed_rx_services"]==[]
    assert not uv["signed"] and not uv["installable"]

    # A hypothetical future decoder requesting a tone-gate input is
    # explicitly K6-only until UV-21 adds and proves a native provider.
    spec=dict(module_tool.CATALOG["rx_status"])
    spec["required_timed_rx_services"]=["tone-gate-poll"]
    monkeypatch.setitem(module_tool.CATALOG,"rx_status",spec)
    assert module_tool.admission("rx_status","k6-fd6818b")[
        "required_timed_rx_services"]==["tone-gate-poll"]
    with pytest.raises(ValueError,match="missing timed RX.*tone-gate"):
        module_tool.admission("rx_status","uv21-v006")
    with pytest.raises(ValueError,match="missing timed RX.*tone-gate"):
        module_tool.admission("rx_status","k6-fd6818")
    spec["required_timed_rx_services"]=["af-pcm-s16"]
    with pytest.raises(ValueError,match="missing timed RX.*af-pcm"):
        module_tool.admission("rx_status","k6-fd6818b")


def test_cw_source_decoder_moved_to_common_without_mcu_dependency():
    common=ROOT/"c/common/flux_cwid.c"
    header=ROOT/"c/common/flux_cwid.h"
    assert common.is_file() and header.is_file()
    code=common.read_text()
    assert '#include "flux_cwid.h"' in code
    import re
    implementation=re.sub(r"/\*.*?\*/","",code,flags=re.S)
    for forbidden in ("fd_read(","fd_write(","GP0","0x480","GPIOB",
                      "DMA_CCR","k6_mod.h","uv21_mod.h"):
        assert forbidden not in implementation
    oldc=(ROOT/"c/k6/cwid.c").read_text()
    oldh=(ROOT/"c/k6/cwid.h").read_text()
    assert '#include "../common/flux_cwid.c"' in oldc
    assert '#include "../common/flux_cwid.h"' in oldh
    module=(ROOT/"c/k6/mod/cwlisten.c").read_text()
    assert '#include "../flux_k6_tone_backend.h"' in module
    assert "flux_tone_gate_event_t" in module
    assert "detector.poll(" in module
    assert not any(x in module for x in ("->fd_read(","->fd_write(",
                                            "0x0b","0x09","0x24"))
    backend=(ROOT/"c/k6/flux_k6_tone_backend.h").read_text()
    assert all(x in backend for x in ("0x09","0x24","0x0b","0x0c","0x02"))


def test_same_shared_cw_decoder_compiles_as_k6m_and_u2m():
    from modem import k6mod
    code,entry=k6mod.build(str(PROBE),
        cflags=k6mod.CFLAGS+["-DFLUX_MODULE_TARGET_K6=1"])
    assert 100<len(code)<3400 and entry==0
    ref=os.environ.get("FLUX_UV21_REFERENCE")
    if not ref:
        pytest.skip("set FLUX_UV21_REFERENCE for U2M native source build")
    # Native compiler with the UV-21's own CPU + ABI2.
    script="""
import sys,json
from modem import uv21mod
code,entry=uv21mod.build(sys.argv[1],defines=['FLUX_MODULE_TARGET_UV21=1'])
print(json.dumps({'bytes':len(code),'entry':entry}))
"""
    out=subprocess.check_output([sys.executable,"-c",script,str(PROBE)],
        cwd=ref,text=True)
    result=json.loads(out)
    assert 100<result["bytes"]<3400 and result["entry"]==0


def test_legacy_k6_module_executes_pure_cw_probe_without_radio_action():
    sys.path.insert(0,str(ROOT/"tests"))
    from test_k6_i2s import START,run
    from modem import k6mod
    code,entry=k6mod.build(str(PROBE),
        cflags=k6mod.CFLAGS+["-DFLUX_MODULE_TARGET_K6=1"])
    retval,lines,_,writes=run({**START},code=(code,entry),level=2,
                               rx_hz=440_850_000,count=70_000_000)
    assert retval==8,(retval,lines)
    assert lines==["CW test synthetic shared decoder ok"]
    assert not writes


def test_shared_cw_decoder_executes_in_linked_uv21_native_emulator():
    """Synthetic codec only; signed with the emulator TEST KEY, no physical RX."""
    ref=os.environ.get("FLUX_UV21_REFERENCE")
    if not ref:
        pytest.skip("pinned UV-21 source required")
    import flux_uv21_reference as reference
    img=reference.build(ref)
    script=r"""
import pathlib,subprocess,sys
from modem import uv21mod,picmod
from sim.uv21 import board
from test_uv21_mod import upload
from test_uv21_surf import until
path=pathlib.Path(sys.argv[1]);source=sys.argv[2]
syms={line[2]:int(line[0],16) for s in subprocess.check_output(
    ['llvm-nm',str(path.with_suffix('.elf'))],text=True).splitlines()
    if len(line:=s.split())==3}
firmware=picmod.key_image(path.read_bytes(),board.KEY)
b=board.UV21Board(firmware,syms,band=[],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
code=uv21mod.build(source,defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b,board.signed(code))
assert ret==8,(ret,out[-850:])
assert 'CW test synthetic shared decoder ok' in out,out[-850:]
assert all(value==0x22 for register,value in b.tx_watch if register==0x36)
assert not b.pins.out(board.B,2)
assert 'surf ram need=' in out or until(b,'surf ram need=',5)[0]
"""
    subprocess.run([sys.executable,"-c",script,img["image"],str(PROBE)],
                   cwd=ref,check=True,timeout=110)
