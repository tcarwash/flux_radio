"""Portable sample core proof compiled as real K6 PIC module (not flashed)."""
import shutil
import subprocess
from pathlib import Path
import pytest
from modem import k6mod

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"tests/c/sample_service_pic_probe.c"
TEST=ROOT/"tests/c/test_sample_service_pic_probe.c"

def test_two_link_address_pic_and_size():
    code,entry=k6mod.build(str(SRC))
    assert entry==16
    assert k6mod.source_level(str(SRC))==2
    assert k6mod.module_name(code)=="SAMPLE CORE"
    assert len(code)<4096  # A proof only, not the actual Data backend.
    assert len(code)<=1200

@pytest.mark.skipif(shutil.which("clang") is None,reason="clang required")
def test_native_readonly_both_k6_variants(tmp_path):
    binary=tmp_path/"test"
    subprocess.run(["clang","-std=c11","-Wall","-Wextra","-Werror",
                   "-fsanitize=address,undefined",str(SRC),str(TEST),
                   "-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
