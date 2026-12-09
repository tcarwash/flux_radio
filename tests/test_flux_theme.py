"""Portable RGB565 theme contracts, with K6 mono compile unaffected."""
from pathlib import Path
import subprocess

def test_rgb565_themes(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/"flux-theme-test"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-DFLUX_ENABLE_RGB565_THEMES","-I",str(root/"c/common"),
                    *[str(root/"c/common"/x) for x in ("flux_display.c","flux_widgets.c","flux_theme.c")],
                    str(root/"tests/c/flux_theme_test.c"),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
