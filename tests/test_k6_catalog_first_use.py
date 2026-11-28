"""First-use Catalog navigation and visible cable operation feedback."""
from pathlib import Path
import subprocess
import shutil
import pytest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_store


@pytest.fixture
def client(tmp_path):
    app = k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'sources.json',cache=tmp_path/'repos'))
    return app.test_client()


def test_new_radio_guide_is_open_until_port_confirmed(client):
    home = client.get('/')
    assert home.status_code == 200
    assert b'class="first-use-guide" open' in home.data
    assert b'Set up USB connection' in home.data
    assert b'compatible Flux firmware' in home.data
    assert b'What do these labels mean?' in home.data or b'Browse modules by development status' in home.data
    client.post('/settings', data={'port': '/dev/ttyUSB9'})
    home = client.get('/')
    assert home.status_code == 200
    assert b'class="first-use-guide" open' not in home.data
    assert b'Check connection' in home.data
    assert b'class="catalog-add-source" open' in home.data
    assert b'Have your own module project?' in home.data


def test_my_radio_is_library_only_and_shows_cable_activity(client):
    client.post('/settings', data={'port': '/dev/ttyUSB9'})
    page = client.get('/radio')
    assert page.status_code == 200
    html = page.data
    assert b'Live radio control</h2>' not in html
    assert b'id="live-tune"' not in html
    assert b'radio-live.js' not in html
    assert b'Radio Control</a>' in html
    assert b'data-radio-task="Reading the radio library' in html
    assert b'data-radio-task="Checking modules for cleanup' in html
    assert b'id="radio-activity"' in html
    assert b'radio-activity.js' in html


def test_control_page_has_auto_refresh_and_busy_state(client):
    client.post('/settings', data={'port': '/dev/ttyUSB9'})
    page = client.get('/control')
    assert page.status_code == 200
    assert b'id="lcd-auto-interval"' in page.data
    assert b'value="5000" selected' in page.data
    assert b'value="0">Manual only' in page.data
    assert b'id="lcd-last-updated"' in page.data
    assert b'id="control-activity"' in page.data
    assert b'id="control-message"' in page.data
    assert page.data.index(b'id="control-activity"') < page.data.index(b'id="radio-lcd"')


def test_navigation_and_settings_remain_accessible(client):
    for path in ('/', '/radio', '/control', '/settings'):
        page = client.get(path)
        assert page.status_code == 200
        assert b'Catalog' in page.data
    assert b'Radio Control' in client.get('/').data


def test_browser_radio_ui_state_machine():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js not installed')
    script = Path(__file__).with_name('k6_catalog_ui_behavior.cjs')
    completed = subprocess.run([node, str(script)],capture_output=True,text=True,timeout=20)
    assert completed.returncode == 0, completed.stdout + '\n' + completed.stderr
    assert 'UI CHECKS PASS' in completed.stdout


def test_memories_radio_actions_have_visible_busy_indicator(client):
    client.post('/settings', data={'port': '/dev/ttyUSB9'})
    page = client.get('/memories')
    assert page.status_code == 200
    assert b'id="memory-radio-activity"' in page.data
    assert b'id="memory-radio-activity-text"' in page.data
    script = (Path(__file__).resolve().parents[1] / 'tools/k6_store_templates/static/memories.js').read_text()
    assert 'setRadioBusy(true' in script
    assert "activity.hidden=!busy" in script
