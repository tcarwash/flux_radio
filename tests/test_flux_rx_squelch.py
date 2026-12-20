"""Shared RX squelch state machine: no radio driver or embedded dependencies."""
from pathlib import Path
import subprocess

def test_rx_squelch_state_machine(tmp_path):
    root=Path(__file__).resolve().parents[1]
    output=tmp_path/"flux-rx-squelch"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(root/"c/common"),
                    str(root/"c/common/flux_rx_squelch.c"),
                    str(root/"tests/c/flux_rx_squelch_test.c"),
                    "-o",str(output)],check=True)
    subprocess.run([str(output)],check=True)
