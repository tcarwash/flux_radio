#!/usr/bin/env python3
"""Generate one fixed, safely bounded, 300-symbol/s 8-FSK-as-PDM RF lab vector.

Host-only; no serial device, RF, flash, or radio command.
The generated words are loaded by the independently guarded FSK lab module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import numpy as np

from k6_native_fsk_pdm import pdm_encode_frequency_samples
from k6_fsk_lab_vector import words_from_bits,bits_from_words

WORDS = 64
NATIVE_BAUD = 4800
SYMBOL_BAUD = 300
CHIPS_PER_SYMBOL = NATIVE_BAUD//SYMBOL_BAUD
GAIN = 21
MODEL_DEV_HZ = 1205.23  # physical gain-21 +/- 1205 Hz plateau estimate, not calibrated
BENCH_FREQUENCY_HZ = 433500000


def build(seed=607):
    rng=np.random.default_rng(seed)
    # Early known level staircase; later symbols are held out of sync/cal fit.
    staircase=[0,7,1,6,2,5,3,4]*3
    symbols=np.array(staircase+rng.integers(0,8,20).tolist(),dtype=np.uint8)
    assert len(symbols)==44
    desired=(symbols.astype(float)-3.5)*300.
    chips=pdm_encode_frequency_samples(np.repeat(desired,CHIPS_PER_SYMBOL),
                                       deviation_hz=MODEL_DEV_HZ)
    # Explicit packet payload starts with 256 alternating chips, followed by
    # short long-run calibration. The silicon may add its own preamble/sync.
    prefix='01'*128 + '0'*32 + '1'*32
    bits=prefix+''.join(str(int(x)) for x in chips)
    values=words_from_bits(bits)
    assert len(values)==64 and bits_from_words(values)==bits
    wire=b''.join(int(w).to_bytes(2,"little") for w in values)
    sha=hashlib.sha256(wire).hexdigest()
    lines=[
        "/* GENERATED: isolated Flux 8-level native-FSK frequency-DAC test.",
        " * Chip preamble/sync excluded. Do not transmit without an approved",
        " * TXDOG-protected, fixture-gated lab module.",
        f" * FIFO words LE SHA256 {sha} */",
        "#ifndef FLUX_FSK_PDM300_VECTOR_H",
        "#define FLUX_FSK_PDM300_VECTOR_H",
        "#include <stdint.h>",
        f"#define FSK_LAB_VECTOR_WORDS {WORDS}u",
        f"#define FSK_LAB_VECTOR_BITS {WORDS*16}u",
        f"#define FSK_LAB_BAUD {NATIVE_BAUD}u",
        "#define FSK_LAB_BAUD_WORD 0xc194u",
        f"#define FSK_LAB_GAIN {GAIN}u",
        f"#define FSK_LAB_FREQUENCY_HZ {BENCH_FREQUENCY_HZ}u",
        "static const uint16_t fsk_lab_words[FSK_LAB_VECTOR_WORDS] = {",
    ]
    for idx in range(0,len(values),8):
        lines.append("    "+", ".join(f"0x{w:04x}u" for w in values[idx:idx+8])+",")
    lines.extend(["};","#endif",""])
    doc={
        "project":"Flux","kind":"8fsk_pdm300","frequency_hz":BENCH_FREQUENCY_HZ,
        "native_baud":NATIVE_BAUD,"symbol_baud":SYMBOL_BAUD,
        "native_chips_per_symbol":CHIPS_PER_SYMBOL,
        "native_fsk_gain_code":GAIN,
        "deviation_hz_hypothesis_from_gain21_iq":MODEL_DEV_HZ,
        "symbols":symbols.astype(int).tolist(),
        "desired_symbol_frequency_offsets_hz":desired.tolist(),
        "symbol_count":len(symbols),
        "calibration_segment_bits": {
            "alternating_preamble":[0,256],
            "binary_low_hold":[256,288],
            "binary_high_hold":[288,320],
            "8fsk_pdm_symbols":[320,1024]
        },
        "fifo_words":64,"fifo_bits":len(bits),
        "payload_wire_order":"low byte first per 16-bit word; MSB first in each byte",
        "payload_sha256_le_words":sha,
        "payload_bytes_hex":wire.hex(),
        "payload_bits":bits,
        "pdm_chip_bits":''.join(str(int(x)) for x in chips),
        "seed":seed,"rx_analysis_synchronization_training_symbols":16,
        "rx_analysis_heldout_symbols":len(symbols)-16,
        "source":"first-order phase-error 1-bit frequency-DAC model; phase accumulator persists across symbols",
        "transmitted":False,
        "not_a_calibrated_emissions_or_interoperability_result":True
    }
    return "\n".join(lines),doc


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--header",required=True,type=Path)
    p.add_argument("--manifest",required=True,type=Path)
    p.add_argument("--seed",type=int,default=607)
    p.add_argument("--overwrite",action="store_true")
    a=p.parse_args(argv)
    if a.header.resolve()==a.manifest.resolve():
        p.error("header and manifest must differ")
    if (a.header.exists() or a.manifest.exists()) and not a.overwrite:
        p.error("refusing to overwrite generated vector")
    if not 0<=a.seed<2**32:
        p.error("seed must be 32-bit unsigned")
    h,d=build(seed=a.seed)
    a.header.parent.mkdir(parents=True,exist_ok=True)
    a.manifest.parent.mkdir(parents=True,exist_ok=True)
    a.header.write_text(h)
    a.manifest.write_text(json.dumps(d,indent=2)+"\n")
    print("host-only fixed 64-word 300 baud 8FSK-PDM vector",d["payload_sha256_le_words"])
    return 0


if __name__=="__main__":
    raise SystemExit(main())
