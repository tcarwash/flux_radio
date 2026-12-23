from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_foreground_navigation(tmp_path):
    exe=tmp_path/"app-nav"
    subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-O2",
                    "-I"+str(ROOT),str(ROOT/"tests/c/flux_app_nav_test.c"),
                    "-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=5)
