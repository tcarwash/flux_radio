#!/usr/bin/env python3
"""Read-only gate for K6 shared mailbox/notices/standby resident SRAM0 budget.

Never edits firmware. Deliberately rejects a candidate that does not leave
reserved RAM0 headroom, or an ELF whose bus allocation cannot be verified.
The known size constants are asserted against host and Thumbv6-M C layouts
by tests; revise them if the headers change. No SPI or radio I/O.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_ram0_audit import audit

LEGACY_PACKET_BUS_BYTES = 708
NOTIFICATION_SHELF_BYTES = 240
STANDBY_POLICY_BYTES = 24
SHARED_SERVICES_BYTES = 976
DEFAULT_RESERVE_BYTES = 256
RAM0_START = 0x20000100
RAM0_END = 0x20001000


def owned_packet_bytes(elf: str) -> int:
    """Find the linked Rust mailbox by symbol/address, not a feature guess.

    If it is absent, estimate the whole new service. If it is already in
    SRAM0, incremental cost is only the new fields. A mailbox in SRAM1 or
    an unknown state is *not* counted as free RAM0 by this calculation.
    """
    output = subprocess.check_output(['llvm-nm','-S',str(elf)],text=True)
    matches=[]
    for line in output.splitlines():
        parts=line.split()
        if len(parts)!=4 or not parts[-1].endswith('K6MB_BUS'):
            continue
        address=int(parts[0],16)
        size=int(parts[1],16)
        matches.append((address,size,parts[-1]))
    if not matches:
        return 0
    if len(matches)!=1:
        raise ValueError('Ambiguous linked packet bus symbols; refusing budget approval')
    address,size,name=matches[0]
    if size < LEGACY_PACKET_BUS_BYTES:
        raise ValueError('Unexpected linked packet bus layout; refusing approval')
    if RAM0_START <= address and address+size <= RAM0_END:
        return LEGACY_PACKET_BUS_BYTES
    return 0


def project(headroom: int, packet_owned: int, minimum_free: int=DEFAULT_RESERVE_BYTES) -> dict:
    if type(headroom) is not int or headroom<0 or type(packet_owned) is not int or packet_owned not in (0,LEGACY_PACKET_BUS_BYTES):
        raise ValueError('Invalid RAM0 baseline or existing packet-bus ownership')
    if type(minimum_free) is not int or minimum_free<0:
        raise ValueError('Invalid minimum reserve')
    added=SHARED_SERVICES_BYTES-packet_owned
    remaining=headroom-added
    return dict(ram0_free_before=headroom,existing_packet_bytes=packet_owned,
                incremental_bytes=added,ram0_free_projected=remaining,
                min_free_required=minimum_free,allowed=remaining>=minimum_free)


def inspect(elf: str, *, mode: str='small', minimum_free: int=DEFAULT_RESERVE_BYTES) -> dict:
    baseline=audit(elf,mode)
    owned=owned_packet_bytes(elf)
    return dict(elf=str(Path(elf)),mode=mode,baseline=baseline,
                **project(baseline['ram0_free'],owned,minimum_free))


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf',help='existing linked firmware ELF (read-only)')
    parser.add_argument('--mode',choices=['1','small','stack'],default='small')
    parser.add_argument('--minimum-free',type=int,default=DEFAULT_RESERVE_BYTES)
    args=parser.parse_args()
    try:
        result=inspect(args.elf,mode=args.mode,minimum_free=args.minimum_free)
    except (OSError,ValueError,AssertionError,subprocess.CalledProcessError) as exc:
        print(json.dumps(dict(allowed=False,error=str(exc)),indent=2))
        return 2
    print(json.dumps(result,indent=2))
    return 0 if result['allowed'] else 2


if __name__=='__main__':
    raise SystemExit(main())
