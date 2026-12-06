#!/usr/bin/env python3
"""AIOC-fed GP0 PGA12 RF characterization (dummy load; explicit one-shot TX).

Stages reproducible audio in a private evidence folder, and, if explicitly
armed, uses the previously hardware-qualified PTT/SDR/Catalog guards. It does
not flash, swap modules, or run GP0 using the conflicting serial Live runner.
Physical sampling is ~44ms even though a full raw RF packet dump takes ~19s.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import wave
import numpy as np
import k6_gp0_pga_one_radio_smoke as lab
from k6_gp0_pga_aioc_compare import extract, measure

PGA12_SHA='fc0d3aba8199ccc5d6304b186ee37b67b287201f8fe33ce31ab38cb641bf5cb5'
WAV_RATE=48000
WAV_SEC=25
BASE=lab.EVIDENCE

def render_wav(path:Path, hz:float, dbfs:float, silence=False):
    if not (100.0<=hz<=3500.0 and -48<=dbfs<=-3 and math.isfinite(hz) and math.isfinite(dbfs)):
        raise ValueError('Requires 100-3500Hz, -48..-3 dBFS')
    t=np.arange(WAV_RATE*WAV_SEC,dtype=np.float64)/WAV_RATE
    pcm=np.zeros(len(t),dtype=np.float64) if silence else (10**(dbfs/20))*np.sin(2*np.pi*hz*t)
    fade=round(.02*WAV_RATE)
    pcm[:fade]*=np.arange(fade)/fade
    pcm[-fade:]*=np.arange(fade)[::-1]/fade
    s=np.round(pcm*32767).clip(-32768,32767).astype('<i2')
    # Dry-run and execute share exactly the same immutable staged WAV.
    # Never reuse a pre-existing file with different samples/parameters.
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(WAV_RATE)
        w.writeframes(s.tobytes())
    raw=buf.getvalue()
    expected=hashlib.sha256(raw).hexdigest()
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise FileExistsError(f'Existing stimulus differs from requested one: {path}')
    else:
        with path.open('xb') as f:f.write(raw)
    return expected

def configure(tag,wav):
    lab.MODULE_REPORT=BASE/'gp0-pga12-replace-report.json'
    report=json.loads(lab.MODULE_REPORT.read_text())
    if not (report.get('status')=='PASS' and report.get('pga_code')==12 and
            report.get('module_envelope_sha256')==PGA12_SHA):
        raise RuntimeError('PGA12 physical module readback report mismatch')
    lab.MODULE_SHA256=PGA12_SHA
    lab.MODULE_NAME='GP0 PGA RAW'
    lab.MENU_REF=BASE/'gp0-ui-catalog-pga12-selected-20261205.png'
    lab.TAG=tag
    lab.IQ=BASE/(tag+'.c64')
    lab.METADATA=BASE/(tag+'.rx.json')
    lab.RUN=BASE/(tag+'.run.json')
    lab.MARKER=BASE/(tag+'.one-shot-consumed')
    lab.READY=BASE/(tag+'.receiver-ready.json')
    lab.HOLD=19.0
    lab.RX_SECONDS=29.0
    lab.PTT_WATCHDOG=22.0
    lab.MAX_TEST_HOLD=20.0
    lab.AUDIO_WAV=wav
    lab.SESSION_KIND='PGA12-AIOC-stimulus'
    if any(p.exists() for p in (lab.IQ,lab.METADATA,lab.RUN,lab.MARKER,lab.READY)):
        raise FileExistsError('One-shot tag already consumed; no repeat')
    return lab.aioc_playback_device()

def rf_activity(iq:Path, *, rate=128000, minimum_nominal_final_second=15):
    """Distinguish early RF termination from missing packet decoder hypotheses.

    Only measures received IQ power, never guesses what bytes were transmitted.
    The final on-air second is deliberately coarse (one-second windows).
    """
    data=np.memmap(iq,dtype='<c8')
    seconds=len(data)//rate
    if seconds<20:raise ValueError('Truncated RF recording; no on-air qualification')
    db=[]
    for i in range(seconds):
        x=data[i*rate:(i+1)*rate]
        power=np.mean(x.real.astype('f8')**2+x.imag.astype('f8')**2)
        db.append(round(10*math.log10(max(float(power),1e-20)),2))
    background=float(np.median(db[-5:]))
    active=[i for i,power in enumerate(db) if power>background+15]
    return {'per_second_power_db':db, 'background_db':round(background,2),
            'active_start_second':min(active) if active else None,
            'active_last_second':max(active) if active else None,
            'rf_ended_early':not active or max(active)<minimum_nominal_final_second,
            'rf_activity_is_energy_only_not_payload_validation':True}


def summarize(iq,hz,silence,tag,wav_sha,audio_dev):
    row,idx,values=extract(iq,allow_recovery=True)
    row['rf_activity']=rf_activity(iq)
    row.update(tag=tag,stimulus_hz=hz,stimulus_silence=silence,
               stimulus_wav_sha256=wav_sha,alsa_device=audio_dev,
               physical_rf_crc_only=True)
    if silence:
        row['raw_silence_rms_counts']=round(float(values.std()),6)
        row['raw_silence_mean_counts']=round(float(values.mean()),6)
    else:
        row['fit']=measure(idx,values,known_tone_hz=hz)
    row['raw_at_endpoint_count']=int(np.count_nonzero((values<=0)|(values>=64)))
    return row

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hz',type=float,default=500.)
    p.add_argument('--dbfs',type=float,default=-12.)
    p.add_argument('--silence',action='store_true')
    p.add_argument('--tag',required=True,help='Unique immutable evidence tag (letters, numbers, dashes)')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--dummy-load-confirmed',action='store_true')
    a=p.parse_args()
    if not (2<=len(a.tag)<=85 and all(c.islower() or c.isdigit() or c=='-' for c in a.tag)):
        p.error('Invalid immutable evidence tag')
    if a.execute and not a.dummy_load_confirmed:
        p.error('PTT needs --execute --dummy-load-confirmed')
    wav=BASE/(a.tag+'-aioc.wav')
    record=BASE/(a.tag+'-results.json')
    if record.exists():
        raise FileExistsError('Unique evidence files already exist')
    device=configure(a.tag,wav)
    print('AIOC_MATCHED_SAME_USB',device,flush=True)
    wav_sha=render_wav(wav,a.hz,a.dbfs,a.silence)
    print('STIMULUS_READY',json.dumps({'tag':a.tag,'wav':str(wav),
           'sha256':wav_sha,'hz':a.hz,'dbfs':a.dbfs,'silence':a.silence}),flush=True)
    if not a.execute:
        print('DRY_RUN_NO_PTT (unique audio is staged)',flush=True)
        return
    lab.do_smoke()
    row=summarize(lab.IQ,a.hz,a.silence,a.tag,wav_sha,device)
    with record.open('x') as fp:json.dump(row,fp,indent=2,sort_keys=True)
    print('CRC_GATED_PHYSICAL_RESULT',json.dumps(row,sort_keys=True),flush=True)

if __name__=='__main__': main()
