"""Reversible size-only Flux key dispatch tuning, without capability changes."""
from pathlib import Path
import importlib.util
import subprocess
import sys
import shutil

import pytest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"firmware/k6-aura/apply-inbox-headroom.py"
BUILD=ROOT/"firmware/k6-aura/build-fd6818b.sh"

def patcher():
    spec=importlib.util.spec_from_file_location("inbox_headroom",SOURCE)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def fake_generated(tmp_path):
    file=tmp_path/"src/app/keys.rs"
    file.parent.mkdir(parents=True)
    m=patcher()
    file.write_text("\n".join(
       "// original generated key path\n"+func+"\n    // unchanged behavior\n}\n"
       for func in m.ANCHORS))
    return file

def test_enabled_build_uses_four_noinline_boundaries(tmp_path):
    m=patcher()
    f=fake_generated(tmp_path)
    baseline=f.read_bytes()
    m.apply(f,True)
    after=f.read_text()
    assert after.count(m.MARK)==4
    for anchor in m.ANCHORS:
        assert after.count(m.MARK+"\n"+anchor)==1
    # Re-application must not accumulate annotations.
    m.apply(f,True)
    assert after==f.read_text()
    m.apply(f,False)
    assert f.read_bytes()==baseline
    m.apply(f,False)
    assert f.read_bytes()==baseline

def test_opt_out_never_changes_unmarked_generated_source(tmp_path):
    m=patcher()
    f=fake_generated(tmp_path)
    f.write_text("unrelated generated keys\n")
    before=f.read_bytes()
    m.apply(f,False)
    assert f.read_bytes()==before

def test_patch_aborts_on_unsupported_or_preannotated_source(tmp_path):
    m=patcher()
    bad=tmp_path/"keys.rs"
    bad.write_text("do not change\n")
    with pytest.raises(ValueError,match="generated Aura"):
        m.apply(bad,True)
    f=fake_generated(tmp_path)
    original=f.read_text()
    f.write_text(original.replace(m.ANCHORS[0],"#[inline(always)]\n"+m.ANCHORS[0]))
    with pytest.raises(ValueError,match="conflicting inline"):
        m.apply(f,True)
    assert f.read_text().count(m.MARK)==0

def test_build_switch_default_off_and_explicitly_gated():
    s=BUILD.read_text()
    assert "case \"${K6_INBOX_HEADROOM:-0}\" in" in s
    assert 'K6_DESIGNER_SERVICE:-0' in s and 'K6_PACKET_MAILBOX:-0' in s
    assert s.count("$PACK_CFG$INBOX_RUSTFLAGS")==2
    assert 'INBOX_RUSTFLAGS=" -C llvm-args=-inline-threshold=12"' in s
    assert 'python3 "$HERE/apply-inbox-headroom.py"' in s
    if shutil.which("sh"):
        subprocess.run(["sh","-n",str(BUILD)],check=True,timeout=10)
