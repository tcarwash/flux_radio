"""Native widget contract tests, including actual raster bounds and ring order."""
from pathlib import Path
import subprocess

def test_widget_contract(tmp_path):
    repo=Path(__file__).resolve().parents[1]
    exe=tmp_path/"flux-widgets"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(repo/"c/common"),str(repo/"c/common/flux_display.c"),
                    str(repo/"c/common/flux_widgets.c"),str(repo/"tests/c/flux_widgets_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
