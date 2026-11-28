"""Accessible, source-grounded physical K6 button guide in the Catalog."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import k6_store


def test_guide_is_browsable_without_serial_or_radio(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'config',cache=tmp_path/'cache'))
    client=app.test_client()
    page=client.get('/guide/buttons')
    assert page.status_code==200
    assert b'Radio buttons' in page.data
    assert b'K6' in page.data
    for section in (b'id="common"',b'id="explore"',b'id="surf"',b'id="notes"'):
        assert section in page.data
    for key in (b'VFO/MR',b'SIDE1',b'SIDE2',b'BAND',b'A/B',b'MENU',b'Hold',b'600 ms'):
        assert key in page.data
    assert b'not transmit' in page.data
    assert b'quiet simplex' in page.data
    assert b'module' in page.data
    assert b'Radio Control' in page.data
    assert b'href="/guide/buttons"' in client.get('/').data
    assert b'href="/guide/buttons"' in client.get('/control').data
    assert b'href="/guide/buttons"' in client.get('/radio').data


def test_guide_is_declared_as_current_behavior_not_an_abi_promise():
    text=(Path(__file__).resolve().parents[1]/'tools/k6_store_templates/button_guide.html').read_text()
    for phrase in ('current Flux EXPLORE and SURF shortcuts',
                   'not universal mappings',
                   'Not every firmware or module implements every key',
                   'Handoff is not transmit authorization',
                   'help-deck module'):
        assert phrase in text


def test_live_radio_status_does_not_shift_lcd_layout(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'config'))
    client=app.test_client()
    client.post('/settings',data={'port':'/dev/ttyUSB9'})
    page=client.get('/control')
    assert page.status_code==200
    assert b'id="control-activity" hidden' not in page.data
    assert b'id="control-spinner" hidden' in page.data
    root=Path(__file__).resolve().parents[1]
    css=(root/'tools/k6_store_templates/static/radio-control.css').read_text()
    assert 'height:46px;min-height:46px;max-height:46px' in css
    assert 'height:64px;min-height:64px;max-height:64px' in css
    assert 'aspect-ratio:1.85;min-height:0' in css
