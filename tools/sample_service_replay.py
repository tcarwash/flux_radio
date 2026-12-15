#!/usr/bin/env python3
"""Replay an existing PA11 NPZ through the actual C service and gap-aware host decoder.
No sample contents or frame bytes printed or saved. Requires local PA11 research checkout.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT=Path(__file__).resolve().parents[1]

def run(path,pa11_root,skip_frame=0xffffffff):
    sys.path.insert(0,str(pa11_root))
    from modem.pa11_stream import BoundedAX25Consumer,PCMChunk
    with np.load(path,allow_pickle=False) as d:
        raw=np.asarray(d["samples"])
        rate=float(d["measured_sample_rate_hz"])
    if raw.ndim!=1 or raw.dtype not in (np.dtype("uint8"),np.dtype("uint16")) or not 0<len(raw)<=32768 or len(raw)%64 or not 6000<=rate<=96000 or raw.max()>65535:
        raise ValueError("unsupported capture")
    if skip_frame != 0xffffffff and (skip_frame < 64 or skip_frame >= len(raw)-64 or skip_frame % 64):
        raise ValueError("skip must select an interior aligned block")
    # Reversible conversion of unsigned counts to signed PCM, no normalization.
    bias=128 if raw.dtype.itemsize==1 else 32768
    pcm=(raw.astype(np.int32)-bias).astype("<i2")
    with tempfile.TemporaryDirectory() as td:
        exe=Path(td)/"replay"
        src=ROOT/"c/common"
        subprocess.run(["clang","-std=c11","-Wall","-Wextra","-Werror","-I",str(src),
                        str(src/"sample_service.c"),str(src/"sample_capture.c"),
                        str(ROOT/"tests/c/sample_capture_replay.c"),"-o",str(exe)],check=True)
        output=subprocess.check_output([str(exe),str(round(rate)),str(skip_frame)],input=pcm.tobytes())
    consumer=BoundedAX25Consumer(rate)
    frames=[]; count=0; gaps=0; previous=0; expected=len(raw)-(64 if skip_frame<len(raw) and skip_frame%64==0 else 0)
    pos=0
    while pos<len(output):
        first,gap,n=struct.unpack_from("<III",output,pos);pos+=12
        if n!=64 or first<previous or first-previous!=gap or first+n>len(raw):raise ValueError("invalid block metadata")
        values=np.frombuffer(output,dtype="<i2",count=n,offset=pos);pos+=2*n
        if not np.array_equal(values,pcm[first:first+n]):raise ValueError("data mismatch")
        frames.extend(consumer.feed(PCMChunk(first,values.astype(np.int32)+bias)))
        count+=n;gaps+=gap;previous=first+n
    frames.extend(consumer.finish())
    if count!=expected:raise ValueError("unexpected sample count")
    return dict(input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),rate_hz=rate,
                input_frames=len(raw),delivered_frames=count,gap_frames=gaps,
                decoder_resets=consumer.resets,crc_valid_frames=len(frames),
                frame_hashes=[hashlib.sha256(x["frame"]).hexdigest() for x in frames],
                sample_integrity=True,offline=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture",type=Path);p.add_argument("--pa11-root",type=Path,required=True)
    p.add_argument("--skip-frame",type=int,default=0xffffffff)
    a=p.parse_args();print(json.dumps(run(a.capture,a.pa11_root.resolve(),a.skip_frame),indent=2))
