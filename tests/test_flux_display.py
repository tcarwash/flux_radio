"""Portable display contract: run on the host without a radio or framebuffer."""
from pathlib import Path
import subprocess

def test_display_contract(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    exe = tmp_path / "flux-display"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-I", str(repo / "c/common"), "-I", str(repo / "c/k6"), "-I", str(repo / "radios/k6"),
                    str(repo / "radios/k6/display_profile.c"),
                    str(repo / "c/common/flux_display.c"),
                    str(repo / "tests/c/flux_display_test.c"), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
