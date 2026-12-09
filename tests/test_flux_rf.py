"""The compile-time K6 RF adapter preserves the existing RX service calls."""
from pathlib import Path
import subprocess


def test_k6_rx_adapter(tmp_path):
    root = Path(__file__).resolve().parents[1]
    exe = tmp_path / "rf"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    str(root / "tests/c/flux_rf_test.c"), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)


def test_virtual_rx_adapter(tmp_path):
    root = Path(__file__).resolve().parents[1]
    exe = tmp_path / "virtual-rf"
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    str(root / "tests/c/flux_virtual_rf_test.c"), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
