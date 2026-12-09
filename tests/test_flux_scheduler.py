"""Native cooperative dispatcher tests."""
from pathlib import Path
import subprocess

def test_scheduler(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"scheduler"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    str(root/"c/common/flux_scheduler.c"),
                    str(root/"tests/c/flux_scheduler_test.c"),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
