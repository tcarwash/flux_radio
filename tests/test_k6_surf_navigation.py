"""Fast key repeat shared by legacy SURF host and close-in IQ UI."""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def test_held_key_acceleration_and_channel_counts():
    cc = shutil.which("cc")
    assert cc, "native C compiler required for SURF navigation tests"
    code = r"""
#include <assert.h>
#include <stdint.h>
#include "surf_scan.h"
int main(void){
    assert(km_surf_quiet_floor(0)==0);
    assert(km_surf_quiet_floor(20)==19);
    /* For a 30-unit wide signal, the fixed quiet reference still shows
       11 units. An on-signal adaptive reference would hide it. */
    assert(30-km_surf_quiet_floor(20)==11);
    assert(km_surf_equalized_level(20,20)==8);
    assert(km_surf_equalized_level(29,20)==17);
    assert(km_surf_equalized_level(14,22)==0);
    assert(km_surf_equalized_level(80,10)==63);
    /* Per-bin calibration corrects fixed response differences that a
       single global noise reference cannot remove. */
    assert(km_surf_equalized_level(31,31)==8 && km_surf_equalized_level(16,16)==8);
    assert(km_surf_nav_period(0)==120);
    assert(km_surf_nav_period(1099)==120);
    assert(km_surf_nav_period(1100)==70);
    assert(km_surf_nav_period(2599)==70);
    assert(km_surf_nav_period(2600)==45);
    assert(km_surf_nav_step(0)==1);
    assert(km_surf_nav_step(1099)==1);
    assert(km_surf_nav_step(1100)==2);
    assert(km_surf_nav_step(2599)==2);
    assert(km_surf_nav_step(2600)==5);
    return 0;
}
"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "main.c").write_text(code)
        subprocess.run([cc, "-O2", "-std=c11", "-I", str(ROOT / "c/k6"),
                        str(p / "main.c"), "-o", str(p / "test")], check=True)
        subprocess.run([str(p / "test")], check=True)
