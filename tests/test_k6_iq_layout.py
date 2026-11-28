"""IQ DMA/scratch/page contracts for the protected-stack configuration."""
from pathlib import Path
import sys
import struct
import os
import json
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_iq_page import SCRATCH,RING
from k6_system_install import pack
from k6_build_identity import image_build_id

def test_iq_workspace_bounds():
    assert RING==4096 and RING & (RING-1)==0 and RING%64==0
    assert RING+8*264<=SCRATCH
    assert RING+2*264+2048<=SCRATCH
    assert SCRATCH%4==0
    assert 11776-SCRATCH>=4096

def test_linked_iq_page_contract():
    path=os.environ.get('K6_SIM_IQ_PACK')
    if not path:pytest.skip('set K6_SIM_IQ_PACK to linked pack')
    p=Path(path)
    f=(p/'firmware.bin').read_bytes()
    receipt=json.loads((p/'firmware.receipt.json').read_text())
    gates=receipt['service_gates']
    assert gates['K6_RAM0']=='stack' and gates['K6_LIVE_SERIAL']=='1'
    images=[(p/name).read_bytes() for name in ('channel-system.bin','iq-system.bin','settings-system.bin')]
    assert len(images[0])<=4096 and len(images[2])<=4096
    assert len(images[1])+SCRATCH<=11776
    base=struct.unpack_from('<I',images[0],20)[0]
    assert struct.unpack_from('<I',images[1],20)[0]==base+SCRATCH
    assert struct.unpack_from('<I',images[2],20)[0]==base
    _,pages,_=pack(f,images,11776)
    assert [id for id,_ in pages]==[18,19,20]
    assert all(page[-16:-8].hex()==image_build_id(f) for _,page in pages)
