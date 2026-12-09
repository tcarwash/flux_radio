"""Fixed-point spectrum averaging; physical replay is not yet integrated."""
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def test_fixed_point_power_helpers(tmp_path):
    src=tmp_path/'test.c'
    src.write_text(r'''
#include <assert.h>
#include "if_power_average.h"
int main(void){
 k6_if_scan_frame_t f={0};
 /* Same original power, two different FFT block scaling gains. */
 f.snapshot.fft[64]=(k6_complex16_t){1024,0};
 f.levels[0]=24+20-16;
 assert(k6_if_frame_exponent(&f)==16);
 uint32_t a=k6_if_power_q8(k6_if_bin_power(f.snapshot.fft[64]),16);
 f.snapshot.fft[64]=(k6_complex16_t){4096,0};
 f.levels[0]=24+24-20;
 assert(k6_if_frame_exponent(&f)==20);
 uint32_t b=k6_if_power_q8(k6_if_bin_power(f.snapshot.fft[64]),20);
 assert(a==b && k6_if_q8_level(a)==28);
 assert(k6_if_power_q8(0xffffffffu,0)==K6_IF_Q8_POWER_CAP);
 assert(k6_if_power_q8(0xffffffffu,8)==K6_IF_Q8_POWER_CAP);
 assert(k6_if_power_ema(K6_IF_Q8_POWER_CAP,K6_IF_Q8_POWER_CAP)==K6_IF_Q8_POWER_CAP);
 assert(k6_if_power_ema(0,400)==100);
 assert(k6_if_power_ema(100,400)==175);
 assert(k6_if_q8_level(0)==0);
 /* A frame with no measurable nonzero power cannot determine exponent. */
 f.levels[0]=0;
 assert(k6_if_frame_exponent(&f)==-1);
 return 0;
}''')
    exe=tmp_path/'test'
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'c/k6'),str(src),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

