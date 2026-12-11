"""Fail-closed research host admission; no hardware or generated build needed."""
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("inbox", [False, True])
def test_scan_api_holes_are_not_executable(tmp_path, inbox):
    from modem import k6mod
    from host_link import gc_sections
    key=bytes(range(16))
    src=tmp_path/'api.c'
    src.write_text(r'''
#include <stdio.h>
#include <stdint.h>
#include "k6_mod.h"
int main(int argc,char **argv) {
  uint8_t b[128]; km_init();
  for(int i=1;i<argc;i++) {
    unsigned n=0,v;
    for(const char *p=argv[i];p[0]&&p[1]&&n<sizeof b;p+=2) {
      if(sscanf(p,"%2x",&v)!=1)return 1;
      b[n++]=(uint8_t)v;
    }
    int r=km_live_lib_verify(b,n);
    printf("%d %d %u\n",r,km_armed(),km_serial_highwater());
  }
}
''')
    binary=tmp_path/'api'
    subprocess.run(['cc','-O1','-ffunction-sections','-fdata-sections',gc_sections(),
        '-DKM_LEVEL=34','-DK6_SCAN_DSP_ABI',*(['-DK6_NATIVE_INBOX_ABI'] if inbox else []),'-DKM_KEY='+','.join(map(str,key)),
        '-I'+str(ROOT/'c/k6'),'-I'+str(ROOT/'c'),str(src),
        str(ROOT/'c/k6/k6_mod.c'),'-o',str(binary)],check=True)
    levels=[25,26,27,28,29,30,31,32,33,34,35]
    images=[k6mod.image(b'\x70\x47',0,i+1,key,lib=24,level=l).hex()
            for i,l in enumerate(levels)]
    rows=[tuple(map(int,x.split())) for x in subprocess.check_output(
        [str(binary),*images],text=True).splitlines()]
    prefix = [(2,0,1),(2,0,2),(2,0,3)]+[(-3,0,3)]*4 if inbox else [(2,0,1)]+[(-3,0,1)]*6
    assert rows==prefix+[(2,0,8),(2,0,9),(2,0,10),(-3,0,10)]


def test_research_pack_is_not_catalog_admitted():
    env={**os.environ,'K6_SCAN_DSP':'1'}
    r=subprocess.run([sys.executable,str(ROOT/'tools/k6_pack_build.py'),'base','scan'],
                     env=env,capture_output=True,text=True)
    assert r.returncode!=0 and 'link-test-only' in r.stderr


def test_invalid_scan_profile_refuses_before_overlay():
    env={**os.environ,'K6_SCAN_DSP':'1','K6_LIVE_SERIAL':'0'}
    r=subprocess.run(['sh',str(ROOT/'firmware/k6-aura/build-fd6818b.sh')],
                     env=env,capture_output=True,text=True)
    assert r.returncode==2 and 'Scan API layout requires live UI, RAM0 stack and no Sotto' in r.stderr
