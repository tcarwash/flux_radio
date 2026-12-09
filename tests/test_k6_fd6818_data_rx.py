"""FD6818 Data research: verified RX-only API, RF gates and stock NOR safety."""
from pathlib import Path
import sys,json
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_target_packs import describe
import flux_k6_fd6818_full as full


def test_original_fsk_rx_cb_uses_driver_not_unavailable_stub():
    text=(full.STAGE/'src/app/pager.rs').read_text()
    for f in ('start','ready','read','stop'):
        name='unsafe extern "C" fn mod_fsk_rx_'+f+'('
        assert name in text
        body=text[text.index(name):text.index('\n}',text.index(name))]
        assert '#[cfg(any(feature = "fd6818b", k6_fd6818_data_rx))]' in body
        assert 'app.radio.fd6818.' in body
    assert 'fn mod_fsk_tx_send(' in text
    body=text[text.index('unsafe extern "C" fn mod_fsk_tx_send(words:'):]
    assert '#[cfg(feature = "fd6818b")]' in body[:1200]
    assert '#[cfg(not(feature = "fd6818b"))]' in body[:1300]
    assert '#[cfg(all(feature = "spilib", not(k6_no_fsk_rx), not(k6_fd6818_data_rx)))]' in text
    assert '#[cfg(all(feature = "spilib", any(k6_no_fsk_rx, k6_fd6818_data_rx)))]' in text


def test_data_research_build_receipt_and_policy():
    p=full.OUT/'profiles/base-scan-designer-data/full-build-receipt.json'
    assert p.is_file()
    receipt=json.loads(p.read_text())
    assert receipt['packs']==['base','scan','designer','data']
    assert receipt['image_bytes']<122880 and receipt['flash_remaining_bytes']>=512
    assert receipt['module_api_level']==23
    assert receipt['rx_only_data_enabled'] is True
    assert receipt['fsk_tx_allowed'] is False
    assert receipt['tx_allowed'] is False
    assert receipt['external_nor_write_range']==['0x110000','0x190000']
    assert receipt['hardware_flash_allowed'] is False
    plan=describe('k6-fd6818',['scan','designer','data'],enforce=True)
    assert 'cardlink' in plan['modules_blocked']
    assert plan['build_environment']['K6_FD6818_RX_ONLY_DATA']=='1'
    assert 'k6_fd6818_data_rx' in (full.STAGE/'build.rs').read_text()


def test_rx_diagnostic_supports_both_k6_variants_without_tx():
    src=(ROOT/'c/k6/mod/rffskrx.c').read_text()
    assert 'chip!=0x4829&&chip!=0x4819' in src
    assert 'fsk_rx_start()' in src and 'fsk_rx_stop()' in src
    assert 'tx_on(' not in src and 'fsk_tx_send(' not in src
