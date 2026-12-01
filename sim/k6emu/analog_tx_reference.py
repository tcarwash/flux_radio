"""Ideal AM / USB / keyed CW transmit *baseband* reference, NOT K6 RF TX.

Complex envelopes are the mathematical target for a future RF backend.
The FD6818B/BK4819-class device has no qualified AM or SSB TX path.
Nothing here accesses an SDR, a radio, GPIO, SPI, or PA registers.
"""
from __future__ import annotations

import argparse
import json
import numpy as np


def _audio(values):
    samples=np.asarray(values,dtype=np.float64)
    if samples.ndim!=1 or not samples.size or not np.all(np.isfinite(samples)):
        raise ValueError('audio must be a nonempty finite 1D sequence')
    if np.max(np.abs(samples))>1.0:
        raise ValueError('audio must be normalized to [-1,1]')
    return samples


def am_baseband(audio, modulation_index=0.8):
    """Carrier amplitude 1 + m*audio, at complex baseband (A3E target).

    This is *not* achievable by enabling the chip's FM mic TX input.
    """
    a=_audio(audio)
    if not np.isfinite(modulation_index) or not 0<=modulation_index<=1:
        raise ValueError('AM modulation index must lie between 0 and 1')
    return (1.0+float(modulation_index)*a).astype(np.complex128)


def usb_baseband(audio):
    """Analytic audio signal (J3E/USB suppressed-carrier IQ target).

    Requires *both* phase and amplitude synthesis in an RF backend; the
    existing K6 RF driver cannot transmit this IQ waveform as-is.
    """
    a=_audio(audio)
    n=len(a)
    spectrum=np.fft.fft(a)
    filt=np.zeros(n)
    filt[0]=1
    if n%2==0:
        filt[n//2]=1
        filt[1:n//2]=2
    else:
        filt[1:(n+1)//2]=2
    return np.fft.ifft(spectrum*filt)


def cw_baseband(key_down, ramp_samples=16):
    """Raised-cosine keyed carrier envelope (A1A reference), no RF I/O."""
    down=np.asarray(key_down)
    if down.ndim!=1 or not down.size or not np.all((down==0)|(down==1)):
        raise ValueError('key_down must be a nonempty binary 1D sequence')
    if type(ramp_samples) is not int or ramp_samples<0:
        raise ValueError('ramp_samples must be a nonnegative integer')
    env=down.astype(np.float64)
    edges=np.diff(np.r_[0,down.astype(np.int8),0])
    for start,end in zip(np.where(edges==1)[0],np.where(edges==-1)[0]):
        k=min(ramp_samples,(end-start)//2)
        if k:
            ramp=np.sin((np.arange(k)+0.5)*np.pi/(2*k))**2
            env[start:start+k]*=ramp
            env[end-k:end]*=ramp[::-1]
    return env.astype(np.complex128)


def tone_sidebands(signal, sample_rate, tone_hz):
    """Return baseband carrier/sideband FFT amplitudes; not an RF measurement."""
    z=np.asarray(signal,dtype=np.complex128)
    if z.ndim!=1 or len(z)<8 or not np.isfinite(z).all():
        raise ValueError('bad complex samples')
    if not sample_rate>0 or not 0<tone_hz<sample_rate/2:
        raise ValueError('bad sample rate or tone frequency')
    freq=np.fft.fftfreq(len(z),1/sample_rate)
    spec=np.fft.fft(z)/len(z)
    at=lambda target:float(abs(spec[np.argmin(abs(freq-target))]))
    return {'carrier':at(0),'usb':at(tone_hz),'lsb':at(-tone_hz)}


def demo(sample_rate=16_000,tone_hz=1_000,n=4096):
    t=np.arange(n)/sample_rate
    audio=np.cos(2*np.pi*tone_hz*t)
    a=am_baseband(audio)
    u=usb_baseband(audio)
    am=tone_sidebands(a,sample_rate,tone_hz)
    usb=tone_sidebands(u,sample_rate,tone_hz)
    return {
        'kind':'IDEAL BASEBAND MODEL ONLY',
        'hardware_rf_transmission':False,
        'sample_rate':sample_rate,
        'tone_hz':tone_hz,
        'am':am,
        'usb':usb,
        'usb_unwanted_sideband_dbc':round(
            20*np.log10(max(usb['lsb'],1e-15)/max(usb['usb'],1e-15)),2),
    }


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json',type=str,default='')
    args=parser.parse_args(argv)
    data=demo()
    result=json.dumps(data,indent=2)
    if args.json:
        from pathlib import Path
        Path(args.json).write_text(result+'\n')
    else:
        print(result)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
