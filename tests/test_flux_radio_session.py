"""Native foreground/background receiver handoff tests."""
from pathlib import Path
import subprocess

def test_radio_session(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"session"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    str(root/"tests/c/flux_radio_session_test.c"),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
