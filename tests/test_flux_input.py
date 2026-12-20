"""Portable input policy has no GPIO or hardware dependencies."""
from pathlib import Path
import subprocess

def test_input_contract(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    exe = tmp_path / "flux-input"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-I", str(repo / "c/common"),
                    str(repo / "tests/c/flux_input_test.c"), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
