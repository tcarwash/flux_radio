"""Platform-independent module catalog navigation, including sparse IDs."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_portable_browser_navigation(tmp_path):
    exe = tmp_path / "browser"
    subprocess.run(
        ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
         "-I" + str(ROOT), str(ROOT / "tests/c/flux_module_browser_test.c"),
         "-o", str(exe)],
        check=True,
    )
    subprocess.run([str(exe)], check=True, timeout=5)
