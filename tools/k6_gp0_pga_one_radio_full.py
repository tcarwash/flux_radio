#!/usr/bin/env python3
"""Bounded 19s bench-only GP0 raw group transmission with 500Hz AIOC mic tone.

Extends the verified 2.6-second SDR-monitored physical PTT setup with one
single-use longer acquisition to recover all 4096 raw group counts over
86 native 4800-FSK packets. Requires user-confirmed dummy load and
physical AIOC GPIO PTT dekey verification.

This IS experimental RF transmit, not an unattended service, and does not
alter MCU firmware, libraries, radio settings, K6 SPI or persistent AIOC
configuration. Hardware timer watchdog and module TX lease remain active.
"""
from pathlib import Path
import math
import os
import sys
import wave
import numpy as np
import k6_gp0_pga_one_radio_smoke as lab

TAG="gp0-raw-air-pga0-500hz-full-20261205-02"
WAV=lab.EVIDENCE/(TAG+"-aioc-mic.wav")
FREQ=500.0
FS=48000
SECONDS=25
LEVEL_DBFS=-12.0

def render_signal_once():
    if WAV.exists():
        raise FileExistsError(f"Refusing to reuse a previous AIOC tone file: {WAV}")
    ns=FS*SECONDS
    time_seconds=np.arange(ns,dtype=np.float64)/FS
    amplitude=10**(LEVEL_DBFS/20)
    pcm=amplitude*np.sin(2*np.pi*FREQ*time_seconds)
    fade=round(.02*FS)
    pcm[:fade]*=np.linspace(0,1,fade,endpoint=False)
    pcm[-fade:]*=np.linspace(1,0,fade,endpoint=False)
    samples=np.round(np.clip(pcm,-1,1)*32767).astype('<i2')
    with WAV.open('xb') as fp:
        with wave.open(fp,'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(FS)
            audio.writeframes(samples.tobytes())
    print("AIOC_TONE_WAV_STAGED",{
        'source':str(WAV),'hz':FREQ,'sample_rate':FS,
        'duration_s':SECONDS,'peak_dBFS':LEVEL_DBFS,
        'bytes':WAV.stat().st_size},flush=True)

def main():
    for suffix in ('.c64','.rx.json','.run.json','.one-shot-consumed','.receiver-ready.json'):
        if (lab.EVIDENCE/(TAG+suffix)).exists():
            raise FileExistsError("Full GP0 raw test already consumed: "+TAG+suffix)
    lab.TAG=TAG
    lab.IQ=lab.EVIDENCE/(TAG+'.c64')
    lab.METADATA=lab.EVIDENCE/(TAG+'.rx.json')
    lab.RUN=lab.EVIDENCE/(TAG+'.run.json')
    lab.MARKER=lab.EVIDENCE/(TAG+'.one-shot-consumed')
    lab.READY=lab.EVIDENCE/(TAG+'.receiver-ready.json')
    lab.SESSION_KIND='full-500hz-baseline'
    lab.HOLD=19.0
    lab.RX_SECONDS=29.0
    lab.PTT_WATCHDOG=22.0
    lab.MAX_TEST_HOLD=20.0
    render_signal_once()
    lab.AUDIO_WAV=WAV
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
