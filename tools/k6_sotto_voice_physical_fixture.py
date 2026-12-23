#!/usr/bin/env python3
"""OFFLINE-only, CRC-complete GP0 RF capture -> deterministic Sotto ISR stimulus.

A full 4096-count physical GP0 recording is about 44 ms. Repeating it to
stress the compiled Cortex-M0 voice path NEVER makes it a continuous radio
speech recording. GPIO bit order is synthetic: only the *genuine popcount*
per 64 reads is preserved, which is the only input to the firmware decimator.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

GROUP_COUNT=4096
CRC_PACKET_COUNT=86


def prepare_crc_verified_iq(iq:Path,out_prefix:Path,*,allow_contiguous:bool=False)->dict:
    """Export exact RF-CRC original groups, optionally one contiguous prefix.

    `allow_contiguous` NEVER reconstructs the missing sequences. It chooses
    the longest actual uninterrupted original-index run only if >=2000
    groups survived the independent per-packet CRC validation.
    """
    import sys
    # The existing standalone RF-IQ extractor imports sibling scripts by
    # bare module name. Supply its own *local code path*, not site-packages.
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from tools.k6_gp0_pga_aioc_compare import extract
    import numpy as np
    raw_path=out_prefix.with_suffix('.raw')
    provenance_path=out_prefix.with_suffix('.provenance.json')
    if raw_path.exists() or provenance_path.exists():
        raise FileExistsError('Refuse to overwrite previously verified physical data')
    row,indices,values=extract(iq,allow_recovery=False)
    if not np.all((values>=0)&(values<=64)&(values==np.floor(values))):
        raise ValueError('Invalid original physical popcounts')
    full=(row['strict_complete'] and row['crc_unique_frames']==CRC_PACKET_COUNT
          and len(indices)==GROUP_COUNT and np.array_equal(indices,np.arange(GROUP_COUNT)))
    if full:
        first,last=0,GROUP_COUNT
        selected=values
    else:
        if not allow_contiguous:
            raise ValueError('Incomplete RF-CRC GP0 source; cannot interpolate or repair missing packets')
        if not (64<=row['crc_unique_frames']<CRC_PACKET_COUNT and
                2000<=len(indices)<GROUP_COUNT and
                len(indices)==len(np.unique(indices)) and
                np.array_equal(indices,np.sort(indices)) and
                np.all((indices>=0)&(indices<GROUP_COUNT))):
            raise ValueError('Insufficient or invalid original RF-CRC contiguous data')
        # Do not cut across even one lost source index: no interpolation,
        # padding, packet rescue, or joining nonadjacent physical samples.
        boundaries=np.r_[0,1+np.flatnonzero(np.diff(indices)!=1),len(indices)]
        spans=[(int(boundaries[i]),int(boundaries[i+1])) for i in range(len(boundaries)-1)]
        start,end=max(spans,key=lambda pair:pair[1]-pair[0])
        if end-start<2000:raise ValueError('No >=2000 consecutive original CRC-valid GP0 groups')
        first,last=int(indices[start]),int(indices[end-1])+1
        selected=values[start:end]
        if last-first!=len(selected):raise ValueError('Original GP0 indices have a missing gap')
    raw=selected.astype('uint8').tobytes()
    digest=hashlib.sha256(raw).hexdigest()
    if full and digest!=row['raw_sha256']:
        raise ValueError('Physical popcount SHA does not match full CRC assembler')
    manifest=dict(schema=1,source_iq=str(iq),source_iq_sha256=row['iq_sha256'],
                  sample_index_start=first,sample_index_end_exclusive=last,
                  exact_source_groups=True,verified_full_crc_packets=CRC_PACKET_COUNT if full else None,
                  original_crc_valid_frames=row['crc_unique_frames'],
                  original_capture_complete=bool(full),source_groups_sha256=digest,
                  source_groups=len(raw),replay_repeats_real_short_capture=True,
                  no_live_audio_or_rf_replay_claim=True,
                  original_capture_only=True,no_missing_samples_invented=True)
    out_prefix.parent.mkdir(parents=True,exist_ok=True)
    with raw_path.open('xb') as f:f.write(raw)
    with provenance_path.open('x') as f:json.dump(manifest,f,indent=2,sort_keys=True)
    return manifest


def repeated_verified_popcounts(raw_path:Path,provenance_path:Path,halves:int)->tuple[bytes,dict]:
    """Validate a private 86-frame original and REPEAT short captured groups.

    The manifest is provenance from prepare_crc_verified_iq, not a security
    signature. Call the extractor again to verify the original IQ as needed.
    """
    if not 1<=halves<=240_000:raise ValueError('Unbounded replay DMA halves')
    info=json.loads(provenance_path.read_text())
    n=info.get('source_groups')
    start=info.get('sample_index_start')
    end=info.get('sample_index_end_exclusive')
    full=(n==GROUP_COUNT and start==0 and end==GROUP_COUNT
          and info.get('verified_full_crc_packets')==CRC_PACKET_COUNT)
    contiguous=(type(n) is int and type(start) is int and type(end) is int
                and 2000<=n<GROUP_COUNT and 0<=start<end<=GROUP_COUNT
                and end-start==n and info.get('verified_full_crc_packets') is None
                and type(info.get('original_crc_valid_frames')) is int
                and 64<=info['original_crc_valid_frames']<CRC_PACKET_COUNT
                and info.get('original_capture_complete') is False)
    if (info.get('schema')!=1 or info.get('exact_source_groups') is not True
        or not (full or contiguous)
        or info.get('replay_repeats_real_short_capture') is not True
        or info.get('no_live_audio_or_rf_replay_claim') is not True
        or info.get('original_capture_only') is not True
        or info.get('no_missing_samples_invented') is not True):
        raise ValueError('Untrusted/incomplete physical RF popcount provenance')
    raw=raw_path.read_bytes()
    if len(raw)!=n or any(p>64 for p in raw):
        raise ValueError('Original RF popcount source has unexpected length or values outside 0..64')
    digest=hashlib.sha256(raw).hexdigest()
    if digest!=info.get('source_groups_sha256'):
        raise ValueError('CRC-verified physical source checksum mismatch')
    size=halves*8
    return ((raw*((size+len(raw)-1)//len(raw)))[:size],
            dict(sha256=digest,original_groups=n,
                 sample_index_start=start,sample_index_end_exclusive=end,
                 verified_crc_frames=CRC_PACKET_COUNT if full else info['original_crc_valid_frames'],
                 original_capture_complete=full,
                 source_iq_sha256=info['source_iq_sha256'],
                 original_capture_repeated=True,continuous_physical_speech=False,
                 modeled_gpio_bits_not_original_dma_bits=True))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iq',required=True,type=Path,help='Original captured 128kHz complex64 RF IQ')
    p.add_argument('--prefix',required=True,type=Path,help='New private output .raw and .provenance.json')
    p.add_argument('--allow-contiguous',action='store_true',
                   help='Use longest actual consecutive >=2000 original CRC-valid groups from an INCOMPLETE RF recording')
    a=p.parse_args()
    print(json.dumps(prepare_crc_verified_iq(a.iq,a.prefix,
                                              allow_contiguous=a.allow_contiguous),indent=2,sort_keys=True))

if __name__=='__main__':main()
