"""Native tile packing, bounds and cooperative refresh scheduler."""
from pathlib import Path
import subprocess

def test_refresh_contract(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"refresh"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(root/"c/common"),str(root/"c/common/flux_display.c"),
                    str(root/"c/common/flux_refresh.c"),str(root/"c/common/flux_widgets.c"),str(root/"tests/c/flux_refresh_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
