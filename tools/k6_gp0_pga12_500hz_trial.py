#!/usr/bin/env python3
"""Single-use 19s physical GP0 PGA12 vs baseline: identical 500Hz AIOC DAC WAV.

Requires verified module replacement report, 446MHz radio, exact
photographed catalog selection and a fresh independent RX-only RTL-SDR.
Never starts a live serial module runner. No firmware/library mutation.
"""
from pathlib import Path
import hashlib
import json
import k6_gp0_pga_one_radio_smoke as lab

TAG='gp0-pga12-500hz-full-20261205-01'
OLD_WAV=lab.EVIDENCE/'gp0-raw-air-pga0-500hz-full-20261205-02-aioc-mic.wav'
EXPECTED_WAV_SHA=None

def main():
    report_path=lab.EVIDENCE/'gp0-pga12-replace-report.json'
    report=json.loads(report_path.read_text())
    required_hash='fc0d3aba8199ccc5d6304b186ee37b67b287201f8fe33ce31ab38cb641bf5cb5'
    assert report['status']=='PASS' and report['pga_code']==12
    assert report['module_envelope_sha256']==required_hash
    assert report['module_name']=='GP0 PGA RAW'
    assert OLD_WAV.is_file() and OLD_WAV.stat().st_size==2400044
    screenshot=lab.EVIDENCE/'gp0-ui-catalog-pga12-selected-20261205.png'
    assert screenshot.is_file()
    lab.MENU_REF=screenshot
    lab.MODULE_REPORT=report_path
    lab.MODULE_SHA256=required_hash
    lab.MODULE_NAME='GP0 PGA RAW'
    lab.TAG=TAG
    lab.IQ=lab.EVIDENCE/(TAG+'.c64')
    lab.METADATA=lab.EVIDENCE/(TAG+'.rx.json')
    lab.RUN=lab.EVIDENCE/(TAG+'.run.json')
    lab.MARKER=lab.EVIDENCE/(TAG+'.one-shot-consumed')
    lab.READY=lab.EVIDENCE/(TAG+'.receiver-ready.json')
    lab.SESSION_KIND='full-500hz-PGA12'
    lab.HOLD=19.0
    lab.RX_SECONDS=29.0
    lab.PTT_WATCHDOG=22.0
    lab.MAX_TEST_HOLD=20.0
    lab.AUDIO_WAV=OLD_WAV
    print('IDENTICAL_BASELINE_AIOC_TONE',hashlib.sha256(OLD_WAV.read_bytes()).hexdigest(),flush=True)
    lab.do_smoke()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--dummy-load-confirmed',action='store_true')
    a=p.parse_args()
    if not (a.execute and a.dummy_load_confirmed):
        p.error('Physical RF test requires --execute --dummy-load-confirmed')
    main()
