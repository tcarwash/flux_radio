"""Exact pinned RF Data RX-only FD6818 updater; serial device unopened."""
import binascii,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_fd6818_data_rx_flash as tool


def test_candidate_pinning_and_safety_receipt():
    image,pages,receipt=tool.prepare()
    assert len(image)==114340 and len(pages)==112
    assert receipt['image_sha256']==tool.EXPECTED_SHA
    assert receipt['packs']==['base','scan','designer','data']
    assert receipt['module_api_level']==23
    assert receipt['rx_only_data_enabled'] and not receipt['fsk_tx_allowed']
    assert receipt['tx_allowed'] is False
    assert receipt['external_nor_write_range']==['0x110000','0x190000']
    for index,packet in enumerate(pages):
        assert len(packet)==1032 and packet[:2]==b'\xaa\x03'
        assert packet[2]==index and packet[3:5]==b'\x04\x00'
        assert packet[5:1029]==image[index*1024:(index+1)*1024].ljust(1024,b'\x00')
        assert int.from_bytes(packet[-3:-1],'big')==binascii.crc_hqx(packet[1:-3],0)


def test_changed_sha_fail_closed(monkeypatch):
    monkeypatch.setattr(tool,'EXPECTED_SHA','0'*64)
    with pytest.raises(ValueError,match='checksum'):
        tool.prepare()


def test_serial_updater_only_boots_after_positive_cable_identity():
    from pathlib import Path
    script=(ROOT/'tools/k6_fd6818_data_rx_flash.py').read_text()
    assert 'cable.handshake(CABLE_HANDSHAKE' in script
    assert "ident.get('protocol')!=5" in script
    assert "cap.get('module_api_max')!=23" in script
    assert script.index('cable.call(CMD_END)')<script.index('catch_window(s,2.0')
    assert script.index('catch_window(s,2.0')<script.index('output=transfer(s,pages')
    assert 'if not catch_window' in script and 'no firmware pages sent' in script


def test_legacy_radio_guard_not_disabled_by_default():
    import inspect
    from k6_fd6818_full_flash import transfer
    assert inspect.signature(transfer).parameters['bootloader_authenticated'].default is False
    txt=inspect.getsource(transfer)
    assert 'if not bootloader_authenticated:' in txt
    assert 'passive=port.read(512)' in txt
    updater=(ROOT/'tools/k6_fd6818_data_rx_flash.py').read_text()
    assert 'bootloader_authenticated=args.serial_update' in updater
