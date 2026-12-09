"""Resource policy is compiled and run independently of the host UI."""
from pathlib import Path
import subprocess

def test_resource_policy(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"resources"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    str(root/"c/common/flux_resources.c"),str(root/"tests/c/flux_resources_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
