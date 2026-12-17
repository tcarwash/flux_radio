"""Portable C core builds into UV-21's real U2M PIC loader.
This is capability probing only; NO on-MCU received audio.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
REF=(ROOT/"../blowfang-uv21-reference-20261208").resolve()
SRC=(ROOT/"tests/c/sample_uv21_pic_probe.c").resolve()
TEST=(ROOT/"tests/c/test_sample_uv21_pic_probe.c").resolve()
HEADER=REF/"radios/uv21/mod/uv21_mod.h"

@pytest.mark.skipif(not HEADER.exists(),reason="pinned UV-21 reference unavailable")
def test_uv21_real_u2m_builder():
    script=(
        "from modem import uv21mod; import sys; "
        "code,entry=uv21mod.build(sys.argv[1]); "
        "assert 0<len(code)<=1500 and entry==0; "
        "print(len(code),entry)"
    )
    r=subprocess.run([sys.executable,"-c",script,str(SRC)],
                     cwd=REF,capture_output=True,text=True,check=True)
    size,entry=map(int,r.stdout.strip().split())
    assert 0<size<=1500 and entry==0

@pytest.mark.skipif(shutil.which("clang") is None or not HEADER.exists(),
                    reason="clang or UV-21 reference unavailable")
def test_uv21_native_synthetic_source_gate(tmp_path):
    binary=tmp_path/"uv21-caps"
    subprocess.run(["clang","-std=c11","-Wall","-Wextra","-Werror",
                    "-fsanitize=address,undefined","-I",str(HEADER.parent),
                    str(SRC),str(TEST),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
