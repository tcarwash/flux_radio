"""Browser-only memory groups preserve Flux packs, not radio-bank metadata."""
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_memories as m
import k6_store


def test_flux_pack_roundtrip_with_optional_category():
    row = m.channel('W7TEST', 146.94, '-', .6)
    row['Category'] = '  Repeaters  '
    packed = m.pack('Local', [row])
    assert packed['version'] == 1
    assert packed['channels'][0]['Category'] == 'Repeaters'
    restored = m.read_pack(json.dumps(packed))
    assert restored[0]['Category'] == 'Repeaters'
    assert restored[0]['Frequency'] == row['Frequency']
    plain = m.channel('NOAA', 162.55, 'off')
    legacy = m.pack('Legacy', [plain])
    assert 'Category' not in legacy['channels'][0]
    assert m.read_pack(json.dumps(legacy))[0] == m.normalize(plain)


def test_csv_drops_category_but_preserves_standard_chirp_fields():
    row = m.channel('APRS', 144.39)
    row['Category'] = 'Packet'
    text = m.write_csv([row])
    assert 'Category' not in text.splitlines()[0]
    imported = m.read_csv(text)[0]
    assert 'Category' not in imported
    assert imported['Frequency'] == row['Frequency']


@pytest.mark.parametrize('bad', [12, {}, 'a' * 33, 'line\nbreak', '\x7f'])
def test_invalid_category_refused_in_pack(bad):
    row = m.channel('K6', 146.52)
    row['Category'] = bad
    with pytest.raises(ValueError, match='category'):
        m.pack('Invalid', [row])


def test_routes_import_export_category(tmp_path):
    client = k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'config')).test_client()
    row = m.channel('SIMPLEX', 146.52)
    row['Category'] = 'Local'
    response = client.post('/memories/export', json={'format': 'fluxmem', 'channels': [row]})
    assert response.status_code == 200
    assert json.loads(response.data)['channels'][0]['Category'] == 'Local'
    imported = client.post('/memories/import', data={'file': (io.BytesIO(response.data), 'memories.fluxmem')})
    assert imported.status_code == 200
    assert imported.json['channels'][0]['Category'] == 'Local'
    radio_view = client.get('/memories').data
    assert b'memory-category-filter' in radio_view
    assert b'memory-category-suggestions' in radio_view
    assert b'memory-categories.js' in radio_view
    assert b'not written into radio memory' in radio_view


def test_browser_category_helpers():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js unavailable')
    cmd = [node, str(Path(__file__).with_name('k6_memory_categories.cjs'))]
    result = subprocess.run(cmd, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'MEMORY CATEGORIES PASS' in result.stdout
