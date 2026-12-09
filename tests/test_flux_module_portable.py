"""One source, multiple Flux module ABIs; no signing or radio writes."""
import hashlib
import json
from pathlib import Path

import pytest

from tools import flux_module_portable as portable


def test_portable_k6_both_backends_identical_without_secret_keys(tmp_path):
    a = portable.compile_module("rx_status", "k6-fd6818b", tmp_path)
    b = portable.compile_module("rx_status", "k6-fd6818", tmp_path)
    for item in (a, b):
        assert item["module_magic"] == "K6M"
        assert item["loader_abi"] == 1 and item["minimum_api_level"] == 2
        assert item["arch"] == "ARMv6-M"
        assert item["signed"] is False and item["installable"] is False
        code = tmp_path / f"rx_status.{item['target']}.code.bin"
        assert code.is_file()
        assert hashlib.sha256(code.read_bytes()).hexdigest() == item["compiler_result"]["sha256"]
        assert 50 < code.stat().st_size < 1000
    assert a["compiler_result"]["sha256"] == b["compiler_result"]["sha256"]


def test_reject_unknown_target_module_and_missing_uv21_checkout(tmp_path):
    for module, target in (("rx_status", "k6-stub"), ("k6_stuff", "k6-fd6818b")):
        with pytest.raises(ValueError, match="unsupported"):
            portable.compile_module(module, target, tmp_path)
    with pytest.raises(ValueError, match="pinned upstream"):
        portable.compile_module("rx_status", "uv21-v006", tmp_path)


def test_uv21_uses_same_source_but_native_compiler_abi(tmp_path):
    import os
    reference = os.environ.get("FLUX_UV21_REFERENCE")
    if not reference:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned checkout")
    k6 = portable.compile_module("rx_status", "k6-fd6818b", tmp_path)
    uv = portable.compile_module("rx_status", "uv21-v006", tmp_path, reference)
    assert uv["source_sha256"] == k6["source_sha256"]
    assert uv["portable_services"] == k6["portable_services"]
    assert uv["module_magic"] == "U2M" and uv["loader_abi"] == 2
    assert uv["arch"] == "ARMv7E-M" and uv["minimum_api_level"] == 1
    assert uv["compiler_result"]["sha256"] != k6["compiler_result"]["sha256"]
    assert not uv["signed"] and not uv["installable"]
    saved = json.loads((tmp_path / "rx_status.uv21-v006.json").read_text())
    assert saved == uv
    assert (tmp_path / "rx_status.uv21-v006.code.bin").stat().st_size < 1000


def test_common_service_prefix_is_compile_checked_and_never_exposes_tx():
    source = portable.MODULES["rx_status"].read_text()
    port = (portable.ROOT / "c/common/flux_module_port.h").read_text()
    assert "_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, say)" in port
    assert "_Static_assert(offsetof(FLUX_MODULE_NATIVE_API, fd_read)" in port
    assert "flux_module_port.h" in source
    assert "radio_api_t" in source
    assert "tx_on" not in source and "tx_pa" not in source
    assert "FLUX_PORTABLE_MODULE(rx_status)" in source
    assert "int k6_main(" in port and "int um_main(" in port


def test_portable_k6_executable_runs_on_cortex_m0_without_tx():
    """Execute the same module source on the real K6 emulator API table."""
    import sys
    sys.path.insert(0, str(portable.ROOT / "tests"))
    from test_k6_i2s import START, run
    from modem import k6mod
    src = str(portable.MODULES["rx_status"])
    code, entry = k6mod.build(src,
                              cflags=k6mod.CFLAGS + ["-DFLUX_MODULE_TARGET_K6=1"])
    result, said, registers, writes = run(
        {**START, 0x00: 0x4829}, code=(code, entry), level=2,
        rx_hz=440_850_000, count=50_000_000)
    assert result == 0x4829, (result, said)
    assert any(f"Flux RX {440_850_000:08x} chip 4829" in line for line in said), said
    assert not any(reg in (0x30, 0x33, 0x36, 0x37) for reg, _ in writes)


def test_portable_uv21_signed_image_runs_on_real_linked_emulator():
    """Test a synthetic test-key package, never a user's private key."""
    import os, subprocess, sys
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned upstream checkout")
    sys.path.insert(0, str(portable.ROOT / "tools"))
    import flux_uv21_reference as reference
    binary = reference.build(source)["image"]
    script = r"""
import pathlib,subprocess,sys
from modem import uv21mod,picmod
from sim.uv21 import board
from test_uv21_mod import upload
from test_uv21_surf import until
path=pathlib.Path(sys.argv[1]);src=sys.argv[2]
syms={a[2]:int(a[0],16) for line in subprocess.check_output(
  ['llvm-nm',str(path.with_suffix('.elf'))],text=True).splitlines()
  if len(a:=line.split())==3}
fw=picmod.key_image(path.read_bytes(),board.KEY)
b=board.UV21Board(fw,syms,band=[],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
code=uv21mod.build(src,defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b,board.signed(code))
assert ret==0x4829,(hex(ret),out[-350:])
assert 'Flux RX ' in out and ' chip 4829' in out,out[-350:]
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
"""
    subprocess.run([sys.executable, "-c", script, binary,
                    str(portable.MODULES["rx_status"])], cwd=source,
                   check=True, timeout=120)



def test_rx_survey_compiles_and_obeys_target_capability_budget(tmp_path):
    assert set(portable.MODULES) == {"rx_status", "rx_survey", "rflimits"}
    assert portable.CATALOG["rx_survey"]["required_rx_services"] == [
        "tune", "rssi-estimate"]
    for target in ("k6-fd6818b", "k6-fd6818"):
        item = portable.compile_module("rx_survey", target, tmp_path)
        assert item["module_magic"] == "K6M"
        assert item["compiler_result"]["bytes"] < 1400
        assert item["arena_spare_bytes"] > item["min_arena_spare_bytes"]
        assert item["required_rx_services"] == ["tune", "rssi-estimate"]
        assert item["signed"] is False and item["installable"] is False
    import os
    ref = os.environ.get("FLUX_UV21_REFERENCE")
    if ref:
        item = portable.compile_module("rx_survey", "uv21-v006", tmp_path, ref)
        assert item["module_magic"] == "U2M"
        assert item["compiler_result"]["bytes"] < 1400
        assert item["arena_spare_bytes"] > item["min_arena_spare_bytes"]


def test_catalog_refuses_missing_services_bad_abi_and_malicious_names(tmp_path, monkeypatch):
    import copy
    from pathlib import Path
    spec = portable.CATALOG["rx_survey"]
    assert not portable.admission("rx_survey", "uv21-v006")["physical_tested"]
    targets = json.loads(portable.TARGETS_PATH.read_text())
    for t in targets["targets"]:
        if t["id"] == "uv21":
            t["rx_services"].remove("rssi-estimate")
    reg = tmp_path / "targets.json"
    reg.write_text(json.dumps(targets))
    monkeypatch.setattr(portable, "TARGETS_PATH", reg)
    with pytest.raises(ValueError, match="missing.*rssi-estimate"):
        portable.admission("rx_survey", "uv21-v006")
    # A module needing no optional RX service remains eligible.
    assert portable.admission("rx_status", "uv21-v006")["module"] == "rx_status"
    for t in targets["targets"]:
        if t["id"] == "uv21":
            t["rx_services"].append("rssi-estimate")
            t["module_abi"] = "K6M / incorrect"
    reg.write_text(json.dumps(targets))
    with pytest.raises(ValueError, match="module ABI"):
        portable.admission("rx_survey", "uv21-v006")

    original = json.loads(portable.CATALOG_PATH.read_text())
    original["modules"][0]["source"] = "../../outside.c"
    invalid = tmp_path / "catalog.json"
    invalid.write_text(json.dumps(original))
    with pytest.raises(ValueError, match="invalid or duplicate"):
        portable.catalog(invalid)


def test_rx_survey_k6_execution_detects_signal_and_refuses_wrong_band():
    import sys
    sys.path.insert(0, str(portable.ROOT / "tests"))
    from test_k6_i2s import START, run
    from test_k6_rxmap import Receiver
    from modem import k6mod
    src = str(portable.MODULES["rx_survey"])
    code, entry = k6mod.build(
        src, cflags=k6mod.CFLAGS + ["-DFLUX_MODULE_TARGET_K6=1"])
    signal = Receiver([(439_515_000, -70, 0, 10**12)])
    regs = {**START, 0: 0x4829, 0x67: signal.rssi, 0x63: signal.noise}
    result, said, _, writes = run(
        regs, code=(code, entry), level=2,
        rx_hz=439_500_000, tune=signal.tune, count=80_000_000)
    assert result >= 1, (result, said)
    assert said[0] == f"RXMAP center={439_500_000:08x}"
    assert any(line.startswith("B ") and "pk=-70" in line for line in said), said
    assert said[-1].startswith("RXMAP hits=")
    assert writes == []
    tuned = []
    result, said, _, writes = run(
        {**START, 0: 0x4829}, code=(code, entry),
        level=2, rx_hz=162_550_000,
        tune=lambda hz,wide,us: tuned.append(hz), count=40_000_000)
    assert result == -4
    assert said == ["RXMAP unsupported VFO range"]
    assert tuned == [] and writes == []


def test_rx_survey_uv21_signed_emulator_receives_and_restores_rx():
    """Emulator-only signed with its synthetic test key, never private keys."""
    import os, subprocess, sys
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned upstream checkout")
    sys.path.insert(0, str(portable.ROOT / "tools"))
    import flux_uv21_reference as reference
    binary = reference.build(source)["image"]
    script = r"""
import pathlib,subprocess,sys
from modem import uv21mod,picmod
from sim.uv21 import board
from test_uv21_mod import upload
from test_uv21_surf import until
p=pathlib.Path(sys.argv[1]);src=sys.argv[2]
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
 ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines()
 if len(v:=line.split())==3}
fw=picmod.key_image(p.read_bytes(),board.KEY)
b=board.UV21Board(fw,syms,
 band=[board.Station('carrier',439515000,-70,width_hz=3000)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
code=uv21mod.build(src,defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b,board.signed(code))
assert ret>=1,(ret,out[-900:])
assert 'RXMAP center=1a323ce0' in out,out[-900:]
assert 'pk=-70' in out or 'pk=-71' in out,out[-900:]
assert 'RXMAP hits=' in out
assert 'surf ram need=' in out or until(b,'surf ram need=',5)[0]
# SURF resumes scanning after a module, so the *instantaneous* RF tune
# is not necessarily its center. Check the lifecycle, not a transient.
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
assert not b.pins.out(board.B,2)
"""
    subprocess.run([sys.executable, "-c", script, binary,
                    str(portable.MODULES["rx_survey"])],
                   cwd=source, check=True, timeout=120)


def test_catalog_stage_is_atomic_on_late_compile_failure(tmp_path, monkeypatch):
    dest = tmp_path / "staged"
    original = portable.compile_module

    def fail_late(name, target, output, ref=None):
        if name == "rx_survey":
            raise ValueError("simulated native compiler rejection")
        return original(name, target, output, ref)

    monkeypatch.setattr(portable, "compile_module", fail_late)
    with pytest.raises(ValueError, match="simulated native"):
        portable.stage(["rx_status", "rx_survey"], "k6-fd6818b", dest)
    assert not dest.exists()
    assert not list(tmp_path.glob(".flux-unsigned-*"))
    # Staging must also protect an existing user directory.
    dest.mkdir()
    (dest / "user-file.txt").write_text("do not overwrite")
    with pytest.raises(ValueError, match="must be empty"):
        portable.stage(["rx_status"], "k6-fd6818b", dest)
    assert (dest / "user-file.txt").read_text() == "do not overwrite"


def test_flux_cli_portable_and_native_catalog_routes(tmp_path):
    import subprocess, sys
    root = portable.ROOT
    def cli(*args):
        return subprocess.check_output(
            [sys.executable, str(root / "tools/flux.py"), "catalog", *args],
            cwd=root, text=True)
    listing=json.loads(cli("--portable","--target","k6-fd6818b","list"))
    assert listing["signed"] is False and len(listing["modules"]) >= 2
    assert {m["module"] for m in listing["modules"]} >= {"rx_status","rx_survey"}
    plan=json.loads(cli("--portable","--target","k6-fd6818b",
                        "--module","rx_survey","plan"))
    assert plan["modules"][0]["required_rx_services"]==["tune","rssi-estimate"]
    dest=tmp_path/"portable"
    staged=json.loads(cli("--portable","--target","k6-fd6818b",
                          "--module","rx_status","--module","rx_survey",
                          "--output",str(dest),"stage"))
    assert not staged["installable"] and not staged["ready_for_radio"]
    assert (dest/"catalog.json").is_file()
    assert (dest/"rx_survey.k6-fd6818b.code.bin").stat().st_size < 1500
    native=json.loads(cli("--target","uv21","list"))
    assert native["abi"]=="U2M" and "rx_survey" not in {
        m["id"] for m in native["modules"]}
    import os
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if source:
        uvdest=tmp_path/"uv"
        uv=json.loads(cli("--portable","--target","uv21-v006",
                          "--module","rx_survey","--source",source,
                          "--output",str(uvdest),"stage"))
        assert uv["modules"][0]["module_magic"]=="U2M"
        assert (uvdest/"rx_survey.uv21-v006.code.bin").is_file()


def test_rx_survey_k6_native_module_screen_and_key_cancel():
    """Optional view is gated at level 6; the base ABI stays level 2."""
    import sys
    sys.path.insert(0,str(portable.ROOT/"tests"))
    from test_k6_i2s import START,run
    from test_k6_rxmap import Receiver
    from modem import k6mod
    src=str(portable.MODULES["rx_survey"])
    code,entry=k6mod.build(src,
        cflags=k6mod.CFLAGS+["-DFLUX_MODULE_TARGET_K6=1"])
    m=Receiver([(439_515_000,-70,0,10**12)])
    lcd={}
    result,said,_,writes=run({**START,0:0x4829,0x67:m.rssi,
        0x63:m.noise},code=(code,entry),level=9,rx_hz=439_500_000,
        tune=m.tune,lcd=lcd,count=80_000_000)
    assert result>=1,(result,said)
    assert not writes
    frames=lcd.get("frames",[])
    assert frames, "K6 level 9 must show native module screen"
    assert any(f["text"][0]=="RX SURVEY" for f in frames)
    assert any(f["bar"][1]==(8,8) for f in frames)
    assert frames[-1]["text"][1]=="DONE  KEY: BACK"
    assert frames[-1]["text"][3].startswith("RXMAP hits=")

    # Keys cancel RX work promptly; don't continue scanning all 8 bins.
    m2=Receiver([(439_515_000,-70,0,10**12)])
    lcd2={}
    stopped, lines, _, writes=run({**START,0:0x4829,0x67:m2.rssi,
        0x63:m2.noise},code=(code,entry),level=9,rx_hz=439_500_000,
        tune=m2.tune,lcd=lcd2,count=80_000_000,
        keys=[(80_000,2_000_000)])
    assert stopped==-2,(stopped,lines)
    assert any(f["text"][1]=="STOPPED" for f in lcd2["frames"])
    assert not any(line.startswith("RXMAP hits=") for line in lines)
    assert writes==[]


def test_portable_view_checks_api_level_for_both_native_display_adapters():
    header=(portable.ROOT/"c/common/flux_module_view.h").read_text()
    assert "#if defined(FLUX_MODULE_TARGET_K6)" in header
    assert "api->level < 6" in header
    assert "k6->lcd_text" in header
    assert "const k6_api_t" in header
    assert "flux_module_action_cancel" in header
    assert "flux_u2m_ui2_t" in header
    assert "api->level<2" in header
    assert "return 0;" in header
    source=portable.MODULES["rx_survey"].read_text()
    assert "flux_module_view_progress" in source
    assert "flux_module_action_cancel" in source


def test_rf_limits_shared_original_kernel_on_k6_with_bounded_tunes_and_lcd():
    """The old RF LIMITS read_at kernel is now called by both target builds."""
    import sys
    sys.path.insert(0,str(portable.ROOT/"tests"))
    from test_k6_i2s import START,run
    from test_k6_rxmap import Receiver
    from modem import k6mod
    src=str(portable.MODULES["rflimits"])
    code,entry=k6mod.build(src,
        cflags=k6mod.CFLAGS+["-DFLUX_MODULE_TARGET_K6=1"])
    assert len(code)<2000
    signal=Receiver([(439_500_000,-70,0,10**12),
                     (433_500_000,-78,0,10**12)])
    lcd={}
    tuned=[]
    def tune(hz,wide,now):
        tuned.append(hz)
        return signal.tune(hz,wide,now)
    got,said,_,writes=run({**START,0:0x4829,0x67:signal.rssi},
        code=(code,entry),level=9,rx_hz=439_500_000,
        lcd=lcd,tune=tune,count=90_000_000)
    assert got==0,(got,said)
    assert said[0]=="rf chip=4829"
    assert sum(x.startswith("rf hz=") for x in said)==4,said
    assert said[-1]=="rf limits complete"
    assert set(tuned)<={439_500_000,439_530_000,145_000_000,145_030_000,
                       223_500_000,223_530_000,433_500_000,433_530_000}
    assert tuned[-1]==439_500_000
    assert lcd["frames"]
    assert lcd["frames"][-1]["text"][1]=="DONE"
    assert not writes
    other_tuned=[]
    bad,lines,_,writes=run({**START,0:0xbad},
        code=(code,entry),level=9,rx_hz=439_500_000,
        tune=lambda hz,w,us:other_tuned.append(hz),count=20_000_000)
    assert bad==-4 and lines==["rf limits: unknown chip"]
    assert not other_tuned and not writes
    bad,lines,_,writes=run({**START,0:0x4829},
        code=(code,entry),level=9,rx_hz=915_000_000,
        tune=lambda hz,w,us:other_tuned.append(hz),count=20_000_000)
    assert bad==-4 and lines==["rf limits: unsupported VFO"]
    assert not other_tuned and not writes


def test_rf_limits_uv21_real_linked_signed_test_key_module_without_tx():
    import os,subprocess,sys
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned UV-21 emulator checkout")
    sys.path.insert(0,str(portable.ROOT/"tools"))
    import flux_uv21_reference as reference
    binary=reference.build(source)["image"]
    script=r"""
import pathlib,subprocess,sys
from modem import uv21mod,picmod
from sim.uv21 import board
from test_uv21_mod import upload
from test_uv21_surf import until
p=pathlib.Path(sys.argv[1]);src=sys.argv[2]
syms={a[2]:int(a[0],16) for line in subprocess.check_output(
    ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines()
    if len(a:=line.split())==3}
fw=picmod.key_image(p.read_bytes(),board.KEY)
b=board.UV21Board(fw,syms,band=[
    board.Station('home',439500000,-72),
    board.Station('uhf',433500000,-83)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
code=uv21mod.build(src,defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b,board.signed(code))
assert ret==0,(ret,out[-1000:])
assert 'rf chip=4829' in out,out[-1000:]
assert 'rf hz=145000000' in out,out[-1000:]
assert 'rf hz=223500000' in out,out[-1000:]
assert 'rf hz=433500000' in out,out[-1000:]
assert 'rf limits complete' in out
assert not any('rf hz=16000000' in x for x in out.splitlines())
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
assert not b.pins.out(board.B,2)
"""
    subprocess.run([sys.executable,"-c",script,binary,
                    str(portable.MODULES["rflimits"])],
                   cwd=source,check=True,timeout=125)
