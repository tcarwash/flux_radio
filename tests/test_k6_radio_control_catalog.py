"""Catalog control page and managed rigctld (no physical K6 needed)."""
import json
import socket
import struct
import sys
import zlib
from contextlib import nullcontext
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_radio_control as rc
import k6_store


class MockLink:
    def __init__(self):
        self.keys = []
        self.calls = []
        self.master = 0
        self.modes = ['FM', 'CW']
        self.hz = [146520000, 433500000]

    def status(self):
        return dict(master=self.master, watching=0, standby_idle=True,
                    transmitting=False, sleeping=False, squelch_open=False,
                    battery_volts=7.65, rssi_dbm=-106,
                    vfos=[dict(hz=h, mode=m, wide=False, memory=False)
                          for h, m in zip(self.hz, self.modes)])

    def capabilities(self):
        return dict(features=['status', 'tune', 'mode', 'vfo', 'screenshot', 'virtual_keys', 'ptt'])

    def health(self):
        return dict(voltage=7.65)

    def screenshot(self):
        return bytes([0xff]) * 1024

    def virtual_key(self, key, *, long=False):
        self.keys.append((key, long))
        return dict(key=key, gesture='long' if long else 'short', queued=True)

    def tune(self, hz):
        self.calls.append(('tune', hz))
        self.hz[self.master] = hz
        return self.status()

    def set_mode(self, mode, wide=False):
        self.modes[self.master] = mode
        return self.status()

    def select_vfo(self, i):
        self.master = i
        return self.status()


class MockManager:
    def __init__(self, link):
        self.link = link
        self.calls = []
        self.state = 'stopped'

    def status(self):
        return dict(state=self.state, serial_port='mock-port', listen_host='127.0.0.1',
                    listen_port=4533, error='', ptt_enabled=False)

    def with_link(self, port, op):
        self.calls.append(port)
        return op(self.link)

    def start(self, port, listen_port):
        self.state = 'running'
        self.calls.append((port, listen_port))
        return self.status()

    def stop(self):
        self.state = 'stopped'
        return self.status()


@pytest.fixture
def catalog(tmp_path):
    app = k6_store.create_app(k6_store.ModuleStore(config=tmp_path / 'config'))
    client = app.test_client()
    client.post('/settings', data={'port': 'mock-port'})
    link = MockLink()
    manager = MockManager(link)
    app.config['rigctld_manager'] = manager
    client.get('/control')
    with client.session_transaction() as sess:
        token = sess['live_radio_token']
    return app, client, manager, link, token


def test_catalog_page_navigation_and_controls(catalog):
    _, client, _, _, _ = catalog
    page = client.get('/control')
    assert page.status_code == 200
    for item in (b'Radio Control', b'Live LCD', b'data-key="MENU"',
                 b'data-key="SIDE1"', b'data-vfo="0"', b'data-vfo="1"',
                 b'rigctld-port', b'4533', b'radio-control.js', b'radio-control.css'):
        assert item in page.data
    assert b'Radio Control' in client.get('/radio').data
    assert b'href="/control"' in client.get('/settings').data


def test_control_routes_read_and_mutate_with_explicit_token(catalog):
    _, client, manager, link, token = catalog
    post = lambda action, **kw: client.post('/control/api/' + action, json={'token': token, **kw})
    assert client.post('/control/api/status', json={}).status_code == 403
    assert post('status').json['vfos'][0]['hz'] == 146520000
    png = post('screenshot')
    assert png.status_code == 200 and png.mimetype == 'image/png'
    assert png.data.startswith(b'\x89PNG\r\n\x1a\n')
    assert png.headers['Cache-Control'] == 'no-store'
    assert post('key', key='UP', long=True).json == dict(key='UP', gesture='long', queued=True)
    assert link.keys == [('UP', True)]
    assert post('tune', hz=146550000).json['vfos'][0]['hz'] == 146550000
    assert post('mode', mode='AM', wide=False).json['vfos'][0]['mode'] == 'AM'
    assert post('vfo', index=1).json['master'] == 1
    assert manager.calls == ['mock-port'] * 6
    assert post('health').json['voltage'] == 7.65


def test_invalid_and_remote_requests_never_access_radio(catalog):
    _, client, manager, _, token = catalog
    post = lambda action, **kw: client.post('/control/api/' + action, json={'token': token, **kw})
    for action, kw in [('tune', {'hz': True}), ('tune', {'hz': 200000000}),
                       ('mode', {'mode': 'not real'}), ('vfo', {'index': True}),
                       ('key', {'key': None})]:
        assert post(action, **kw).status_code == 400
    assert not manager.calls
    assert client.post('/control/api/status', json={'token': token},
                       environ_overrides={'REMOTE_ADDR': '198.51.100.9'}).status_code == 403
    assert client.post('/control/rigctld/start', json={'token': token},
                       headers={'Host': 'untrusted.example'}).status_code == 403
    assert not manager.calls


def test_bridge_defaults_off_and_needs_confirmation(catalog):
    _, client, manager, _, token = catalog
    post = lambda action, **kw: client.post('/control/rigctld/' + action, json={'token': token, **kw})
    assert post('status').json['state'] == 'stopped'
    assert post('start', listen_port=4533).status_code == 400
    assert post('stop').status_code == 400
    assert post('start', confirm='start', listen_port=4533).json['state'] == 'running'
    assert manager.calls == [('mock-port', 4533)]
    assert post('stop', confirm='stop').json['state'] == 'stopped'
    assert post('status').json['state'] == 'stopped'


def test_lcd_png_native_page_order_and_length():
    pages = bytearray(1024)
    pages[0] = 1  # top-left black dot
    pages[128 + 127] = 128  # bottom-right of page 1 black dot
    png = rc.lcd_png(bytes(pages))
    assert png.startswith(b'\x89PNG\r\n\x1a\n')
    assert struct.unpack('>II', png[16:24]) == (128, 64)
    chunks = []
    cursor = 8
    while cursor < len(png):
        n = struct.unpack_from('>I', png, cursor)[0]
        kind = png[cursor + 4:cursor + 8]
        data = png[cursor + 8:cursor + 8 + n]
        assert struct.unpack_from('>I', png, cursor + 8 + n)[0] == zlib.crc32(kind + data)
        chunks.append((kind, data))
        cursor += 12 + n
    rows = zlib.decompress(next(data for kind, data in chunks if kind == b'IDAT'))
    assert len(rows) == 64 * 129 and rows[0] == 0
    assert rows[1] == 0 and rows[2] == 255 and rows[15 * 129 + 128] == 0
    with pytest.raises(ValueError):
        rc.lcd_png(bytes(1023))


def test_managed_bridge_owns_one_serial_session_and_reuses_it(monkeypatch, local_socket_access):
    import contextlib
    link = MockLink()
    held = []
    @contextlib.contextmanager
    def fake_lock(port, **kw):
        held.append(('lock', port))
        try:
            yield
        finally:
            held.append(('unlock', port))
    @contextlib.contextmanager
    def fake_port(*args):
        held.append(('open', 1))
        yield object()
        held.append(('close', 1))
    monkeypatch.setattr(rc, 'serial_lock', fake_lock)
    monkeypatch.setattr(rc, 'open_port', fake_port)
    monkeypatch.setattr(rc, 'LiveLink', lambda port: link)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        listen_port = probe.getsockname()[1]
    manager = rc.ManagedRigctld()
    assert manager.status()['state'] == 'stopped'
    try:
        started = manager.start('mock-port', listen_port)
        assert started['state'] == 'running' and started['ptt_enabled'] is False
        assert manager.with_link('mock-port', lambda item: item.status())['master'] == 0
        assert manager.with_link('mock-port', lambda item: item.tune(146560000))['vfos'][0]['hz'] == 146560000
        with socket.create_connection(('127.0.0.1', listen_port), timeout=2) as conn:
            f = conn.makefile('rwb')
            f.write(b'f\nT 1\n'); f.flush()
            assert f.readline() == b'146560000\n'
            assert f.readline() == b'RPRT -11\n'
        with pytest.raises(RuntimeError, match='already'):
            manager.start('mock-port', listen_port)
        with pytest.raises(Exception):
            manager.with_link('different-port', lambda item: item.status())
    finally:
        assert manager.stop()['state'] == 'stopped'
    assert held.count(('lock', 'mock-port')) == 1
    assert held.count(('open', 1)) == 1
    assert held.count(('unlock', 'mock-port')) == 1


def test_manager_listener_collision_fails_closed(monkeypatch, local_socket_access):
    import contextlib
    link = MockLink()
    monkeypatch.setattr(rc, 'serial_lock', lambda *a, **kw: nullcontext())
    monkeypatch.setattr(rc, 'open_port', lambda *a: nullcontext())
    monkeypatch.setattr(rc, 'LiveLink', lambda *a: link)
    with socket.socket() as occupied:
        occupied.bind(('127.0.0.1', 0))
        occupied.listen()
        manager = rc.ManagedRigctld()
        with pytest.raises(RuntimeError):
            manager.start('mock-port', occupied.getsockname()[1])
        assert manager.status()['state'] == 'error'
        assert manager.status()['ptt_enabled'] is False


@pytest.fixture
def local_socket_access(request):
    try:
        request.getfixturevalue('socket_enabled')
    except pytest.FixtureLookupError:
        pass


def test_legacy_my_radio_live_buttons_share_managed_bridge(catalog):
    _, client, manager, _, token = catalog
    manager.state = 'running'
    response = client.post('/radio/live/status', json={'token': token})
    assert response.status_code == 200
    assert response.json['vfos'][0]['hz'] == 146520000
    assert manager.calls == ['mock-port']
    response = client.post('/radio/live/tune', json={'token': token, 'hz': 146560000})
    assert response.json['vfos'][0]['hz'] == 146560000
    assert manager.calls == ['mock-port', 'mock-port']
