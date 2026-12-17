#!/usr/bin/env python3
"""Validate UV-21 *off-radio* AIOC receive audio through portable C sample service.
Reads an existing local WAV only. Never opens a radio, sound card or serial device.
No speech transcription, WAV export or persistent sample copying.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import subprocess
import tempfile
import wave

import numpy as np
from scipy.signal import resample_poly

ROOT=Path(__file__).resolve().parents[1]

def run(path:Path, expected_sha256=None):
    path=Path(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    if expected_sha256 and digest!=expected_sha256:
        raise ValueError("archive SHA-256 mismatch")
    with wave.open(str(path),"rb") as f:
        if (f.getnchannels(),f.getframerate(),f.getsampwidth(),f.getcomptype())!=(1,48000,2,"NONE"):
            raise ValueError("expected 48kHz signed 16-bit mono WAV")
        samples=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2").astype(np.float64)
    if not 0<len(samples)<=48000*60:
        raise ValueError("invalid capture length")
    # Host resampling; this step is NOT a feature of the radio firmware.
    resampled=resample_poly(samples,1,6)
    pcm=np.clip(np.rint(resampled),-32768,32767).astype("<i2")
    complete=(len(pcm)//80)*80
    if not complete:
        raise ValueError("no complete 80-sample blocks")
    pcm=pcm[:complete]
    with tempfile.TemporaryDirectory() as td:
        exe=Path(td)/"host_transport"
        subprocess.run(["clang","-std=c11","-O2","-Wall","-Wextra","-Werror",
                        "-I",str(ROOT/"c/common"),
                        str(ROOT/"c/common/sample_targets.c"),
                        str(ROOT/"c/common/sample_service.c"),
                        str(ROOT/"tests/c/sample_host_af_transport.c"),
                        "-o",str(exe)],check=True)
        output=subprocess.check_output([str(exe)],input=pcm.tobytes())
    total=0
    for pos in range(0,len(output),172):
        first,gap,n=struct.unpack_from("<III",output,pos)
        if first!=total or gap or n!=80:
            raise ValueError("discontinuous transport")
        out=np.frombuffer(output,dtype="<i2",count=n,offset=pos+12)
        if not np.array_equal(out,pcm[first:first+n]):
            raise ValueError("PCM data corruption")
        total+=n
    if total!=complete:
        raise ValueError("frame count mismatch")
    rms=float(np.sqrt(np.mean(pcm.astype(np.float64)**2)))
    return dict(wav_sha256=digest,original_rate_hz=48000,
                service_rate_hz=8000,original_frames=len(samples),
                delivered_frames=total,discarded_final_frames=len(resampled)-complete,
                gap_frames=0,pcm_integrity=True,
                rms_dbfs=round(20*np.log10(max(rms,1e-12)/32768),2),
                scope="USB host audio ONLY; no UV-21 on-MCU sample acquisition",
                serial_or_radio_access=False)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav",type=Path)
    parser.add_argument("--sha256")
    args=parser.parse_args()
    print(json.dumps(run(args.wav,args.sha256),indent=2))
