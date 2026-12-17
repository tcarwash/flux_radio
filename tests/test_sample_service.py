"""Host contract regression and freestanding Cortex-M0 compilation."""
import pathlib
import shutil
import subprocess
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CC = shutil.which("clang")

@pytest.mark.skipif(CC is None, reason="clang required")
def test_sample_service(tmp_path):
    src = ROOT / "c/common"
    exe = tmp_path / "sample-test"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=address,undefined", "-I", str(src),
                    str(src / "sample_service.c"), str(ROOT / "tests/c/test_sample_service.c"),
                    "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
    subprocess.run([CC, "--target=arm-none-eabi", "-mcpu=cortex-m0", "-mthumb",
                    "-Oz", "-ffreestanding", "-fno-builtin", "-Wall", "-Wextra",
                    "-Werror", "-c", str(src / "sample_service.c"),
                    "-o", str(tmp_path / "sample_service.o")], check=True)
