#!/usr/bin/env python3
"""Bounded RTL-SDR capture of a separately authorized K6 dummy-load TX.

RX ONLY. Never commands the radio and never controls PTT. The output is
little-endian complex float32 IQ at the requested sample rate. Emits --ready
only after the RTL device stream is active. Aborts if device is busy.
"""
from __future__ import annotations
import argparse
import json
import time
from pathlib import Path
import numpy as np

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ready',type=Path,required=True)
    p.add_argument('--seconds',type=float,default=12.0)
    p.add_argument('--freq-hz',type=int,default=443500000)
    p.add_argument('--rate',type=int,default=1024000)
    p.add_argument('--gain',type=float,default=20.0)
    a=p.parse_args()
    if not 0<a.seconds<=20 or a.rate not in (1024000,256000) or a.freq_hz!=443500000:
        p.error('Only bounded 443.500 MHz bench RX capture is supported')
    if a.out.exists() or a.ready.exists() or a.out.with_suffix('.json').exists():
        p.error('Refusing to overwrite RF evidence')
    import SoapySDR
    from SoapySDR import SOAPY_SDR_RX,SOAPY_SDR_CF32
    d=SoapySDR.Device(dict(driver='rtlsdr',serial='00000001'))
    s=None
    result={'frequency_hz':a.freq_hz,'sample_rate':a.rate,'requested_seconds':a.seconds,
            'gain_db':a.gain,'dtype':'<c8','radio_control':False,'physical_rf_capture':True,
            'samples':0,'overruns':0,'errors':[]}
    try:
        d.setSampleRate(SOAPY_SDR_RX,0,a.rate)
        d.setFrequency(SOAPY_SDR_RX,0,a.freq_hz)
        d.setGainMode(SOAPY_SDR_RX,0,False)
        d.setGain(SOAPY_SDR_RX,0,a.gain)
        s=d.setupStream(SOAPY_SDR_RX,SOAPY_SDR_CF32,[0])
        d.activateStream(s)
        result['actual_rate']=d.getSampleRate(SOAPY_SDR_RX,0)
        result['actual_center_hz']=d.getFrequency(SOAPY_SDR_RX,0)
        a.ready.write_text(json.dumps({'ready':True,'actual_rate':result['actual_rate'],
                                        'actual_center_hz':result['actual_center_hz']})+'\n')
        print('SDR_CAPTURE_READY',a.out,'center_hz',result['actual_center_hz'],flush=True)
        buff=np.empty(16384,dtype=np.complex64)
        count=int(a.seconds*a.rate)
        start=time.monotonic()
        with a.out.open('xb') as out:
            while result['samples']<count and time.monotonic()-start<a.seconds+5:
                n=min(len(buff),count-result['samples'])
                data=d.readStream(s,[buff],n,timeoutUs=600000)
                if data.ret>0:
                    buff[:data.ret].tofile(out)
                    result['samples']+=data.ret
                elif data.ret==-4:
                    result['overruns']+=1
                else:
                    result['errors'].append(int(data.ret))
                    if len(result['errors'])>=4:break
        result['elapsed_wall_seconds']=time.monotonic()-start
        result['complete']=result['samples']>=count and not result['errors']
        print('SDR_CAPTURE_DONE',json.dumps(result),flush=True)
        if not result['complete']:raise RuntimeError('Partial or failed receiver capture; preserve raw data')
    finally:
        try:
            if s is not None:
                d.deactivateStream(s);d.closeStream(s)
        finally:
            result['file_bytes']=a.out.stat().st_size if a.out.exists() else 0
            a.out.with_suffix('.json').write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
