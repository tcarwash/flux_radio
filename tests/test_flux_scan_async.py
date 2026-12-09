"""Native nonblocking RF ownership and state-machine tests."""
from pathlib import Path
import subprocess

def test_async_scan(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"async-scan"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    str(root/"tests/c/flux_scan_async_test.c"),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
