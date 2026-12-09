"""Portable battery telemetry: counts and factory bars, never fake volts."""
import subprocess
from pathlib import Path

def test_rx_health_no_board_dependencies(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"health"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(root/"c/common"),
                    str(root/"tests/c/flux_rx_health_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
