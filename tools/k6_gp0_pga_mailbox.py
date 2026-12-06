#!/usr/bin/env python3
"""Decode PGA12 4096-group mic meter from existing boot-local MIC_RESULT mailbox.

No device I/O in this module. The caller must return to RX standby and
fetch live command 0x86 independently after the GP0 capture has stopped.
"""
from __future__ import annotations

import base64
import binascii
import math
import struct

VERSION=12
N=4096
FREQUENCIES=(500,1000,2800)
TONE_GROUP_RATE_NOMINAL=92900

def crc16_xmodem(data:bytes)->int:
    value=0
    for byte in data:
        value^=byte<<8
        for _ in range(8):
            value=((value<<1) ^ (0x1021 if value&0x8000 else 0))&0xffff
    return value

def decode_mailbox(response:bytes)->dict:
    if response==b'\x00':
        return {'available':False}
    if len(response)!=45 or response[0]!=1:
        raise ValueError('Expected MIC_RESULT available flag and 44 ASCII bytes')
    try:
        raw=base64.b64decode(response[1:],validate=True)
    except (binascii.Error,ValueError) as exc:
        raise ValueError('Invalid base64 microphone mailbox') from exc
    if len(raw)!=33 or raw[0]!=VERSION or crc16_xmodem(raw[:31])!=int.from_bytes(raw[31:],'little'):
        raise ValueError('Wrong mailbox version, length or CRC')
    version,pga,flags=raw[:3]
    ticks,count=struct.unpack_from('<HH',raw,3)
    summed=struct.unpack_from('<i',raw,7)[0]
    squares=struct.unpack_from('<I',raw,11)[0]
    lo,hi=raw[15:17]
    before=struct.unpack_from('<H',raw,29)[0]
    if (pga!=12 or flags!=3 or count!=N or not 350<=ticks<=1000
            or abs(summed)>32*N or squares>32*32*N
            or not 0<=lo<=hi<=64 or (before>>11)==12):
        raise ValueError('Invalid PGA12 mic result or incomplete physical acquisition')
    mean_dev=summed/count
    residual=max(0.,squares/count-mean_dev**2)
    tones={}
    for j,freq in enumerate(FREQUENCIES):
        i,q=struct.unpack_from('<hh',raw,17+4*j)
        amplitude=2*math.hypot(i*256,q*256)/(127*N)
        tones[str(freq)]={
            'amplitude_raw_counts_peak':round(amplitude,6),
            'iq_re_scaled':i,'iq_im_scaled':q,
        }
    return {
        'available':True,'version':version,'pga_code':pga,'gp0_groups':count,
        'sampling_clock_nominal_for_tone_hz':TONE_GROUP_RATE_NOMINAL,
        'capture_100us_ticks':ticks,'raw_mean_counts':round(32+mean_dev,6),
        'raw_standard_deviation_counts':round(math.sqrt(residual),6),
        'raw_min':lo,'raw_max':hi,
        'fd6818_reg18_before':f'0x{before:04x}',
        'register_restore_verified_by_module':True,
        'tones':tones,
        'measurement':'physical GP0 counts summarized inside K6; no raw IQ samples transmitted',
        'transport':'AIOC serial after module release',
    }
