"""Real C SPI loader and shared tag check; no radio or published resident ABI."""
import ctypes as C
import struct
import subprocess
from pathlib import Path

import pytest
from modem import k6mod
from host_link import gc_sections, exported_symbols

ROOT = Path(__file__).resolve().parents[1]
BASE, SLOT, FLAGS = 0x110000, 0x4000, 0x25
KEY = bytes(range(16))

class Info(C.Structure):
    _fields_ = [('state_bytes', C.c_uint16), ('callback', C.c_uint16),
                ('state_offset', C.c_uint16), ('id', C.c_uint8), ('label', C.c_char * 8), ('rx_profile', C.c_uint8), ('tx_profile', C.c_uint8)]

READ = C.CFUNCTYPE(C.c_int, C.c_uint32, C.c_void_p, C.c_uint32)
WRITE = C.CFUNCTYPE(C.c_int, C.c_uint32, C.c_void_p, C.c_uint32)
ERASE = C.CFUNCTYPE(C.c_int, C.c_uint32)
class Flash(C.Structure):
    _fields_ = [('read', READ), ('prog', WRITE), ('erase', ERASE)]

def image(slot=0, mode=41, state=16, callback=20, label=b'PROBE', code=None, key=KEY):
    if code is None:
        code = b'K6VM' + struct.pack('<BBHHBB8s', 1, mode, state, callback, 1, 0, label) + b'\x00\x20\x70\x47'
    plain = k6mod.image(code, 0, 1, key, lib=slot, cards=True)
    body = bytearray(plain[:-8]); body[13] = FLAGS
    return bytes(body) + k6mod.image_tag(key, body)

@pytest.fixture
def loader(tmp_path):
    # Link only the real library/tag/arming code, discarding unrelated modem paths.
    lib = tmp_path / 'loader.so'
    exports = tmp_path / 'exports.map'
    export_flag = exported_symbols(exports, ('kl_*', 'km_arm', 'km_armed', 'km_run'))
    subprocess.run(['cc', '-shared', '-fPIC', '-O2', '-ffunction-sections',
                    '-fdata-sections', gc_sections(), export_flag,
                    '-DKM_KEY=' + ','.join(map(str, KEY)),
                    str(ROOT/'c/k6/k6_lib.c'), str(ROOT/'c/k6/k6_mod.c'),
                    '-o', str(lib)], check=True)
    dll = C.CDLL(str(lib))
    nor = bytearray(b'\xff' * (32*SLOT))
    def read(addr, buf, n):
        off = addr-BASE
        if off < 0 or off+n > len(nor): return -1
        C.memmove(buf, bytes(nor[off:off+n]), n)
        return 0
    def erase(addr):
        off = addr-BASE
        nor[off:off+4096] = b'\xff'*4096
        return 0
    fl = Flash(READ(read), WRITE(lambda *_: -1), ERASE(erase))
    arena = (C.c_uint8 * 7680)()
    return dll, nor, fl, arena

def put(nor, img, slot=0):
    nor[slot*SLOT:slot*SLOT+len(img)] = img

def load(env, mode=41, cap=7680):
    dll, nor, fl, arena = env
    info = Info()
    r = dll.kl_load_resident(0, C.byref(fl), arena, cap, mode, C.byref(info))
    return r, info

def test_load_authenticates_without_arming_and_places_state(loader):
    dll, nor, fl, arena = loader
    put(nor, image())
    C.memset(arena, 0xAA, len(arena))
    r, info = load(loader)
    assert r == 24 and info.callback == 20 and info.state_offset == 48
    assert bytes(arena[48:64]) == bytes(16) and arena[64] == 0xAA
    assert dll.km_armed() == 0
    assert dll.kl_load(0, C.byref(fl), arena, len(arena)) < 0
    assert dll.kl_page(0, C.byref(fl), arena, len(arena)) < 0
    # Action exports are a separate, optional work-in-progress host extension.
    if hasattr(dll, 'kl_load_action'):
        assert dll.kl_load_action(0, C.byref(fl), arena, len(arena), 41) < 0
    dll.km_arm(arena, 0)
    assert dll.km_run(arena, None) == -3 and dll.km_armed() == 0

@pytest.mark.parametrize('change', ['tag', 'wrong_key', 'callback', 'state', 'label', 'id', 'budget'])
def test_refuses_invalid_provider(loader, change):
    dll, nor, fl, arena = loader
    opts = {'wrong_key': {'key': bytes(16)}, 'callback': {'callback': 22+1},
            'state': {'state': 0}, 'label': {'label': b'A\0B'}, 'id': {'mode': 255}}
    put(nor, image(**opts.get(change, {})))
    if change == 'tag': nor[40] ^= 1
    r, _ = load(loader, cap=63 if change == 'budget' else 7680)
    assert r < 0 and dll.km_armed() == 0

def test_discovery_duplicate_removal_and_expected_identity(loader):
    dll, nor, fl, arena = loader
    put(nor, image())
    assert dll.kl_find_resident(41, C.byref(fl)) == 0
    assert load(loader, mode=42)[0] < 0
    put(nor, image(slot=1), slot=1)
    assert dll.kl_find_resident(41, C.byref(fl)) == -7
    assert dll.kl_remove(1, C.byref(fl)) == 0
    assert dll.kl_find_resident(41, C.byref(fl)) == 0
    assert dll.kl_remove(0, C.byref(fl)) == 0
    assert dll.kl_find_resident(41, C.byref(fl)) == -1
    assert load(loader)[0] < 0

def test_changed_header_between_spi_reads_is_rejected(loader):
    dll, nor, fl, arena = loader
    old = image()
    changed = bytearray(old)
    struct.pack_into('<H', changed, 4, 22)
    changed = bytes(changed[:38]) + k6mod.image_tag(KEY, changed[:38])
    calls = 0
    def read(addr, buf, n):
        nonlocal calls
        calls += 1
        data = old if calls == 1 else changed
        C.memmove(buf, data.ljust(n, b'\0'), n)
        return 0
    race = Flash(READ(read), fl.prog, fl.erase)
    info = Info()
    assert dll.kl_load_resident(0, C.byref(race), arena, len(arena), 41, C.byref(info)) == -2
    assert dll.km_armed() == 0


def test_distinct_mode_probes_survive_slot_relocation(loader):
    import sys
    sys.path.insert(0, str(ROOT / 'tools'))
    from k6_resident_probe import build_probe
    dll, nor, fl, arena = loader
    put(nor, build_probe(2, KEY, mode_id=41, label='MODE A'), 2)
    put(nor, build_probe(7, KEY, mode_id=42, label='MODE B'), 7)
    for mode, slot, label in ((41,2,b'MODE A'),(42,7,b'MODE B')):
        assert dll.kl_find_resident(mode, C.byref(fl)) == slot
        info = Info()
        assert dll.kl_load_resident(slot, C.byref(fl), arena, len(arena), mode, C.byref(info)) > 20
        assert info.id == mode and info.label == label
        assert dll.km_armed() == 0
    assert dll.kl_remove(2, C.byref(fl)) == 0
    put(nor, build_probe(12, KEY, mode_id=41, label='MODE A'), 12)
    assert dll.kl_find_resident(41, C.byref(fl)) == 12
    assert dll.kl_find_resident(42, C.byref(fl)) == 7
    assert dll.kl_load_resident(7, C.byref(fl), arena, len(arena), 41, C.byref(Info())) < 0

@pytest.mark.parametrize('mode,label', [(0,'FM'),(255,'BAD'),(41,''),(41,'too long!'),(41,'A\0B')])
def test_probe_builder_rejects_invalid_identity(mode,label):
    import sys
    sys.path.insert(0, str(ROOT / 'tools'))
    from k6_resident_probe import build_probe
    with pytest.raises(ValueError):
        build_probe(mode_id=mode, label=label)


@pytest.fixture
def analog_loader(loader, tmp_path):
    dll, nor, fl, arena = loader
    lib = tmp_path / 'analog-loader.so'
    exports = tmp_path / 'analog-exports.map'
    export_flag = exported_symbols(exports, ('kl_*', 'km_arm', 'km_armed', 'km_run'))
    subprocess.run(['cc', '-shared', '-fPIC', '-O2', '-ffunction-sections',
                    '-fdata-sections', gc_sections(), export_flag,
                    '-DKM_ANALOG_RESIDENT', '-DKM_KEY=' + ','.join(map(str, KEY)),
                    str(ROOT/'c/k6/k6_lib.c'), str(ROOT/'c/k6/k6_mod.c'),
                    '-o', str(lib)], check=True)
    return C.CDLL(str(lib)), nor, fl, arena


def test_analog_provider_needs_opt_in_and_profile_match(loader, analog_loader):
    from k6_resident_probe import build_probe
    signed_am = build_probe(0, KEY, mode_id=1, rx_profile=1, label='AM RX')
    put(loader[1], signed_am)
    assert loader[0].kl_find_resident(1, C.byref(loader[2])) < 0
    assert load(loader, mode=1)[0] < 0
    put(analog_loader[1], signed_am)
    assert analog_loader[0].kl_find_resident(1, C.byref(analog_loader[2])) == 0
    r,info=load(analog_loader, mode=1)
    assert r > 0 and info.id == 1 and info.rx_profile == 1 and info.label == b'AM RX'
    assert analog_loader[0].km_armed() == 0
    for idx, bad in ((21, 2), (20, 1), (27, 2)):
        forged=bytearray(signed_am)
        forged[idx]=bad
        forged=forged[:-8]+k6mod.image_tag(KEY, forged[:-8])
        put(analog_loader[1], forged)
        assert analog_loader[0].kl_find_resident(1,C.byref(analog_loader[2])) < 0
        assert load(analog_loader, mode=1)[0] < 0
    for params in ({'mode_id':1}, {'mode_id':41,'rx_profile':1},
                   {'mode_id':2,'rx_profile':1}, {'mode_id':1,'rx_profile':3}):
        with pytest.raises(ValueError):
            build_probe(**params)
    signed_usb=build_probe(5, KEY, mode_id=2, rx_profile=2, label='USB RX')
    put(analog_loader[1], signed_am)
    put(analog_loader[1], signed_usb,5)
    assert analog_loader[0].kl_find_resident(2,C.byref(analog_loader[2])) == 5
    assert analog_loader[0].kl_load_resident(
        5,C.byref(analog_loader[2]),analog_loader[3],
        len(analog_loader[3]),1,C.byref(Info())) < 0


@pytest.fixture
def analog_cw_loader(loader, tmp_path):
    dll, nor, fl, arena = loader
    lib=tmp_path/'analog-cw-loader.so'
    exports=tmp_path/'cw-exports.map'
    flag=exported_symbols(exports,('kl_*','km_arm','km_armed','km_run'))
    subprocess.run(['cc','-shared','-fPIC','-O2','-ffunction-sections',
                    '-fdata-sections',gc_sections(),flag,
                    '-DKM_ANALOG_RESIDENT','-DKM_ANALOG_CW_TX',
                    '-DKM_KEY='+','.join(map(str,KEY)),
                    str(ROOT/'c/k6/k6_lib.c'),str(ROOT/'c/k6/k6_mod.c'),
                    '-o',str(lib)],check=True)
    return C.CDLL(str(lib)),nor,fl,arena


def test_explicit_cw_tx_descriptor_rejected_by_rx_only_loader(analog_loader, analog_cw_loader):
    from k6_resident_probe import build_probe
    rx=build_probe(0,KEY,mode_id=3,rx_profile=3,label='CW RX')
    tx=build_probe(0,KEY,mode_id=3,rx_profile=3,tx_profile=3,label='CW RXTX')
    put(analog_loader[1],rx)
    r,info=load(analog_loader,mode=3)
    assert r>0 and info.rx_profile==3 and info.tx_profile==0
    assert analog_loader[0].kl_find_resident(3,C.byref(analog_loader[2]))==0
    put(analog_loader[1],tx)
    assert analog_loader[0].kl_find_resident(3,C.byref(analog_loader[2]))<0
    assert load(analog_loader,mode=3)[0]<0

    put(analog_cw_loader[1],tx)
    r,info=load(analog_cw_loader,mode=3)
    assert r>0 and info.rx_profile==3 and info.tx_profile==3
    assert analog_cw_loader[0].km_armed()==0
    # Both descriptor and authenticated envelope must agree about capability.
    for offset,value in ((20,2),(21,2),(26,1),(27,2)):
        corrupt=bytearray(tx);corrupt[offset]=value
        corrupt=corrupt[:-8]+k6mod.image_tag(KEY,corrupt[:-8])
        put(analog_cw_loader[1],corrupt)
        assert load(analog_cw_loader,mode=3)[0]<0
    for params in ({'mode_id':3,'rx_profile':3,'tx_profile':2},
                   {'mode_id':2,'rx_profile':2,'tx_profile':3},
                   {'mode_id':3,'tx_profile':3},
                   {'mode_id':41,'tx_profile':3}):
        with pytest.raises(ValueError):
            build_probe(**params)
