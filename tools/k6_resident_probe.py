#!/usr/bin/env python3
"""Build the experimental RX-metadata resident probe; never installs or flashes."""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modem import k6mod


def build_probe(slot=0, key=None, serial=1, *, mode_id=41, label="PROBE", rx_profile=0, tx_profile=0):
    if type(rx_profile) is not int or rx_profile not in (0, 1, 2, 3):
        raise ValueError("RX profile must be metadata, AM, USB, or CW")
    if rx_profile:
        if mode_id != rx_profile:
            raise ValueError("analog profile requires its historical mode ID")
    elif type(mode_id) is not int or not 32 <= mode_id <= 254:
        raise ValueError("resident mode ID must be 32..254")
    if type(tx_profile) is not int or tx_profile not in (0, 3):
        raise ValueError("TX profile must be off or keyed CW")
    if tx_profile and (mode_id!=3 or rx_profile!=3):
        raise ValueError("keyed CW TX requires a CW RX provider")
    if not isinstance(label, str) or not 1 <= len(label) <= 8 or any(not 32 <= ord(c) <= 126 for c in label):
        raise ValueError("resident label must be 1..8 printable ASCII characters")
    with tempfile.TemporaryDirectory() as tmp:
        link = Path(tmp) / 'probe.ld'
        link.write_text('''ENTRY(vm_probe)
SECTIONS {
 . = MODULE_BASE;
 .text : { *(.text.vm_probe) *(.text .text.*) *(.rodata .rodata.*) }
 .data : { *(.data .data.* .bss .bss.* COMMON) }
 /DISCARD/ : { *(.ARM.exidx* .ARM.extab* .comment .ARM.attributes) }
}
ASSERT(SIZEOF(.data) == 0, "resident probe cannot have writable statics")
''')
        code, entry = k6mod.build(str(ROOT/'c/k6/vfo_mode_probe.c'),
                                  link=str(link), entry_sym='vm_probe')
    descriptor = b'K6VM' + struct.pack('<BBHHBB8s', 3 if tx_profile else (2 if rx_profile else 1), mode_id, 16, 20+entry, 3 if tx_profile else 1, rx_profile, label.encode('ascii'))
    envelope = k6mod.image(descriptor+code, 0, serial, key, lib=slot, cards=True)
    body = bytearray(envelope[:-8])
    body[13] = 0x25  # LIB | CARDS (legacy execution barrier) | RESIDENT
    return bytes(body) + k6mod.image_tag(key, body)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--slot', type=int, default=0)
    parser.add_argument('--mode-id', type=int, default=41)
    parser.add_argument('--label', default='PROBE')
    parser.add_argument('--rx-profile', choices=('metadata','am','usb','cw'), default='metadata')
    parser.add_argument('--tx-profile', choices=('off','keyed-cw'), default='off')
    parser.add_argument('--key', type=Path, help='omit for cable-only CRC envelope')
    args = parser.parse_args()
    key = bytes.fromhex(args.key.read_text().strip()) if args.key else None
    if key is not None and len(key) != 16:
        parser.error('key file must contain 32 hex digits')
    args.out.write_bytes(build_probe(args.slot, key, mode_id=args.mode_id, label=args.label, rx_profile={'metadata':0,'am':1,'usb':2,'cw':3}[args.rx_profile],
                                      tx_profile={'off':0,'keyed-cw':3}[args.tx_profile]))
