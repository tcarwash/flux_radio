#!/usr/bin/env python3
"""Strict ELF/binary acceptance gate for experimental native Inbox images."""
from pathlib import Path
import argparse
import json
import subprocess
import sys
from k6_shared_api27_link_gate import verify

SYMBOLS=(
    'k6_inbox_status','k6_inbox_copy','k6_inbox_local_action',
    'k6_shared_probe_init','k6_shared_probe_battery',
    'k6_shared_probe_packet_failure','k6_shared_vfo_unread',
)
FLASH_MARGIN=512

def gate(elf:Path,image:Path)->dict:
    linked=verify(elf,image)
    symbols=[r.split()[-1] for r in
             subprocess.check_output(['llvm-nm','-S',str(elf)],text=True).splitlines()
             if len(r.split())==4]
    for name in SYMBOLS:
        if symbols.count(name)!=1:
            raise ValueError(f'exactly one resident/native Inbox symbol required: {name}')
    if linked['flash_free']<FLASH_MARGIN:
        raise ValueError(f'native Inbox flash reserve below {FLASH_MARGIN} B')
    # The C-owned 976-byte bus and six API27 callbacks have been verified by
    # k6_shared_api27_link_gate; this requires the *native* read/action path too.
    return dict(**linked, native_inbox=True,
                required_native_functions=list(SYMBOLS),
                min_flash_margin=FLASH_MARGIN,
                simulator_only=True, hardware_qualified=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf',type=Path)
    p.add_argument('image',type=Path)
    a=p.parse_args()
    try:result=gate(a.elf,a.image)
    except (ValueError,OSError,AssertionError,subprocess.CalledProcessError) as e:
        print(json.dumps({'allowed':False,'error':str(e)},indent=2))
        sys.exit(2)
    print(json.dumps(result,indent=2))
