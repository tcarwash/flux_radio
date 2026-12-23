#!/usr/bin/env python3
"""Create a one-module K6RS bundle for the post-run AIOC PGA12 meter.

This is offline only. All physical installs use the guarded slot25 replacement
workflow and a pre-existing byte-for-byte SPI backup; no flash here.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modem import k6mod
from tools.k6_module_resources import attach,check_fit,manifest_match

SOURCE=Path(__file__).resolve().parents[1]/'c/k6/mod/gp0_pga_mailbox.c'
RESOURCE={'ram_scratch_bytes':4740,'spi_workspace_bytes':0}
NAME='GP0 PGA MTR'
BENCH=Path('/home/tyler/flux-bench/sotto-aioc-20261205')
DIR=BENCH/'gp0-pga-mailbox-vfo446-20261205'

def build():
    if DIR.exists():
        raise FileExistsError('Output directory already exists; no overwrite')
    code,entry=k6mod.build(str(SOURCE))
    if k6mod.module_name(code)!=NAME or entry!=k6mod.bin_entry(code) or len(code)>2400:
        raise ValueError('Unexpected meter build ABI/name/size')
    packed=attach(code,RESOURCE)
    free=check_fit(RESOURCE,len(packed),12800,api_level=30)
    if free<4740+1024:
        raise ValueError('Insufficient compact module arena scratch')
    if not packed.endswith(packed[-16:]) or packed[-16:-12]!=b'K6RS':
        raise ValueError('Missing signed resource trailer')
    DIR.mkdir(parents=True,exist_ok=False)
    bundle=DIR/'bundle-meter-pga12'
    bundle.mkdir(exist_ok=False)
    (DIR/'gp0-pga-mailbox-12-vfo446.bin').write_bytes(code)
    (bundle/'module.bin').write_bytes(packed)
    manifest={
      'format':1,'build':'slot-independent module','build_id':'0000000000000000',
      'library':[{'id':'org.ag7su.flux.gp0-pga-meter',
                  'kind':'module','file':'module.bin','name':NAME,
                  'level':30,'resources':RESOURCE}],
      'sha256':{'module.bin':hashlib.sha256(packed).hexdigest()}}
    (bundle/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    manifest_match(manifest['library'][0],packed)
    meta={'pga_code':12,'module_api_level':30,'module_name':NAME,
          'target_vfo_hz':446000000,'bytes':len(code),
          'sha256':hashlib.sha256(code).hexdigest(),
          'signed_envelope_sha256':hashlib.sha256(packed).hexdigest(),
          'estimated_scratch_headroom_bytes':free}
    (DIR/'manifest.json').write_text(json.dumps({'modules':[meta]},indent=2)+'\n')
    print(json.dumps(meta,indent=2))
if __name__=='__main__':build()
