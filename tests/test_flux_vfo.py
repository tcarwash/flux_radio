"""Portable RX VFO engine; no platform or RF driver dependencies."""
import subprocess
from pathlib import Path

def test_common_vfo_without_radio(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"flux-vfo"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(root/"c/common"),
                    str(root/"c/common/flux_vfo.c"),
                    str(root/"tests/c/flux_vfo_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
