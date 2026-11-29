"""CardLink RX frame parity/reassembly, all offline and without radio/SDR."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import shutil
import subprocess
import sys
import zlib

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_cardlink_rx as rx


def valid_record(card_id=9, *, callsign=b'K7A', raster=b'\x55'*8):
    assert len(raster)==8
    palette=bytes((0,0,0,15,15,15))
    body=callsign+palette+raster
    header=(b'PXK6'+bytes((1,0))+card_id.to_bytes(2,'big')+
            bytes((8,8,2,1,len(callsign),0))+len(body).to_bytes(2,'big'))
    before=header+body
    return before+zlib.crc32(before).to_bytes(4,'big')


def frames(record: bytes,transfer_id=77):
    meta=rx.make_record_meta(record)
    result=[rx.Frame(rx.BEGIN,transfer_id,0,meta)]
    for off in range(0,len(record),8):
        raw=record[off:off+8]
        result.append(rx.Frame(rx.DATA,transfer_id,1+off//8,raw.ljust(8,b'\0')))
    result.append(rx.Frame(rx.END,transfer_id,len(result),meta))
    return result


def wire(seq):
    return b''.join(rx.encode_frame(f) for f in seq)


def test_valid_record_and_canonical_receiver_round_trip():
    record=valid_record()
    details=rx.validate_pxk6(record)
    assert details['card_id']==9 and details['callsign']=='K7A'
    assert details['width']==details['height']==8
    result=rx.decode_stream(wire(frames(record)))
    assert result['completed_cards']==[{'transfer_id':77,**details}]
    assert not result['can_transmit'] and not result['has_radio_access']
    assert result['receiver_mode'].startswith('decoded frame bytes only')


def test_unaligned_noise_and_swapped_fifo_word_order():
    record=valid_record()
    data=wire(frames(record))
    swapped=b''.join(bytes(sum(([f[i+1],f[i]] for i in range(0,16,2)),[]))
                     for f in (data[j:j+16] for j in range(0,len(data),16)))
    scanned=list(rx.scan_frames(b'\0random prefix'+swapped+b'noise'))
    assert len(scanned)==len(frames(record))
    stream=b'\0random prefix'+swapped+b'noise'
    assert rx.decode_stream(stream)['completed_cards'][0]['card_id']==9
    assert len(list(rx.scan_frames(stream,accept_swapped_words=False)))==0


def test_out_of_order_duplicate_data_and_wrong_transfer_ids():
    record=valid_record()
    parts=frames(record)
    obj=rx.Receiver()
    seq=[parts[0],parts[2],parts[1],parts[1],
         rx.Frame(rx.DATA,999,2,parts[2].payload),*parts[2:]]
    results=[obj.push(f) for f in seq]
    assert results[-1] and results[-1][1]==record
    assert len(obj.completed)==1 and obj.duplicates==1
    assert obj.ignored>=2


def test_crc_mismatch_and_missing_frame_cannot_complete():
    record=valid_record()
    stream=bytearray(wire(frames(record)))
    stream[16+4]^=1  # damage first DATA frame's CRC
    result=rx.decode_stream(bytes(stream))
    assert result['completed_cards']==[]
    assert result['candidate_crc_valid_frames']==len(frames(record))-1
    missing=frames(record)
    assert rx.decode_stream(wire(missing[:-2]+missing[-1:]))['completed_cards']==[]


def test_incomplete_padded_tail_denied_then_correct_retransmission():
    record=valid_record()
    parts=frames(record)
    last=parts[-2]
    count=len(record)%8
    assert count>0
    corrupt=rx.Frame(rx.DATA,last.transfer_id,last.sequence,
                     last.payload[:count]+b'\0'*(7-count)+b'\x01')
    obj=rx.Receiver()
    for f in parts[:-2]:obj.push(f)
    assert obj.push(corrupt) is None and obj.invalid>=1
    assert obj.push(last) is None
    assert obj.push(parts[-1])[1]==record


def test_wrong_end_crc_version_and_wrong_card_record_denied():
    record=valid_record()
    parts=frames(record)
    obj=rx.Receiver()
    for frame in parts[:-1]:obj.push(frame)
    bad_end=rx.Frame(rx.END,77,parts[-1].sequence,b'\0'*8)
    assert obj.push(bad_end) is None
    assert obj.invalid>=1
    assert obj.push(parts[-1])[1]==record
    # Valid CardLink frame CRC and BEGIN/END CRC32 are not sufficient to
    # accept a non-PXK6 binary payload as a saved card.
    fake=b'WRONG'+b'\0'*30
    obj=rx.Receiver()
    for f in frames(fake):obj.push(f)
    assert obj.completed==[] and obj.invalid>=1


def test_invalid_record_structure_padding_and_crc32():
    good=valid_record()
    for wrong in (
        good[:4]+bytes([2])+good[5:],
        good[:8]+bytes([0])+good[9:],
        good[:-1]+bytes([good[-1]^1]),
        valid_record(raster=b'\xff'*8)[:],  # valid two-color indices 0/1
    )[:3]:
        with pytest.raises(ValueError):
            rx.validate_pxk6(wrong)
    assert rx.validate_pxk6(valid_record(raster=b'\xff'*8))['width']==8
    assert rx.crc16(b'123456789')==0x29B1


def test_complete_replay_dedup_and_limit():
    record=valid_record()
    obj=rx.Receiver()
    for f in frames(record):obj.push(f)
    for f in frames(record):obj.push(f)
    assert len(obj.completed)==1 and obj.duplicates>=1
    assert len(obj.received)==0
    assert rx.decode_stream(b'noise')['completed_cards']==[]


def test_scan_input_cap_and_cli_explicit_record_output(tmp_path,capsys):
    record=valid_record()
    stream=tmp_path/'demod.frames'
    stream.write_bytes(wire(frames(record)))
    assert rx.cli([str(stream)])==0
    report=capsys.readouterr().out
    assert '"saved": false' in report and not list(tmp_path.glob('*.pxk6'))
    out=tmp_path/'records'
    assert rx.cli([str(stream),'--out',str(out)])==0
    saved=list(out.glob('*.pxk6'))
    assert len(saved)==1 and saved[0].read_bytes()==record
    assert saved[0].stat().st_mode&0o777==0o600
    with pytest.raises(FileExistsError):rx.cli([str(stream),'--out',str(out)])
    with pytest.raises(ValueError,match='at most'):
        list(rx.scan_frames(b'\0'*(rx.MAX_INPUT_BYTES+1)))


def test_fixture_source_is_not_a_radio_or_usb_control_path():
    source=(ROOT/'tools/k6_cardlink_rx.py').read_text()
    assert 'CardLink 16-byte' in source
    assert 'no RF demodulator' in source.lower() or 'An RF FSK demodulator is still needed' in source
    for forbidden in ('rtlsdr_open','serial.Serial','tx_on(','tx_off(','fl_prog(','fl_erase(','send_control('):
        assert forbidden not in source


@pytest.mark.skipif(not shutil.which('cc'),reason='C compiler unavailable')
def test_cardlink_wire_crc_and_pxk6_record_match_production_c(tmp_path):
    so=tmp_path/'libcard.so'
    cmd=['cc','-std=c11','-O2','-shared','-fPIC',
         str(ROOT/'c/k6/card_air.c'),
         str(ROOT/'c/k6/card_record.c'),
         str(ROOT/'c/k6/crc32.c'),'-o',str(so)]
    subprocess.run(cmd,check=True,capture_output=True,timeout=20)
    lib=C.CDLL(str(so))
    class CFrame(C.Structure):
        _fields_=[('kind',C.c_uint8),('transfer_id',C.c_uint16),
                  ('sequence',C.c_uint16),('payload',C.c_uint8*8)]
    lib.k6_card_air_encode.argtypes=[C.POINTER(CFrame),C.POINTER(C.c_uint8)]
    lib.k6_card_air_encode.restype=C.c_int
    lib.k6_card_air_decode.argtypes=[C.POINTER(C.c_uint8),C.POINTER(CFrame)]
    lib.k6_card_air_decode.restype=C.c_int
    lib.pxk6_crc32.argtypes=[C.POINTER(C.c_uint8),C.c_size_t]
    lib.pxk6_crc32.restype=C.c_uint32
    lib.pxk6_card_open.argtypes=[C.POINTER(C.c_uint8),C.c_size_t,C.c_void_p]
    lib.pxk6_card_open.restype=C.c_int
    record=valid_record()
    cdata=(C.c_uint8*len(record)).from_buffer_copy(record)
    assert lib.pxk6_crc32(cdata,len(record))==zlib.crc32(record)
    assert lib.pxk6_card_open(cdata,len(record),C.create_string_buffer(256))==0
    for f in frames(record):
        cframe=CFrame(f.kind,f.transfer_id,f.sequence,
                      (C.c_uint8*8).from_buffer_copy(f.payload))
        buffer=(C.c_uint8*16)()
        assert lib.k6_card_air_encode(C.byref(cframe),buffer)==0
        assert bytes(buffer)==rx.encode_frame(f)
        decoded=CFrame()
        assert lib.k6_card_air_decode(buffer,C.byref(decoded))==0
        assert (decoded.kind,decoded.transfer_id,decoded.sequence,bytes(decoded.payload))==(
            f.kind,f.transfer_id,f.sequence,f.payload)
    with pytest.raises(ValueError):
        rx.decode_frame(b'\x00'*16)
