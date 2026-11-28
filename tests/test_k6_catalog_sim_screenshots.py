"""Catalog preview is a verified simulator artifact, never a remote/user URL."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_store


def setup_shot(tmp_path, monkeypatch):
    slug = 'demo-module'
    local = tmp_path / 'local-modules' / slug
    local.mkdir(parents=True)
    blob = b'K6NMDEMO\0' + bytes(range(16))
    (local / 'module.bin').write_bytes(blob)
    manifest = dict(format=1, build_id='0000000000000000',
                    library=[dict(kind='module', id='org.test.demo', file='module.bin', name='DEMO', level=1)],
                    sha256={'module.bin': hashlib.sha256(blob).hexdigest()})
    (local / 'manifest.json').write_text(json.dumps(manifest))
    (local / 'README.md').write_text('# Demo module\n\nSample.\n')
    shots = tmp_path / 'templates' / 'static' / 'module-shots'
    shots.mkdir(parents=True)
    png = b'\x89PNG\r\n\x1a\n' + b'fake image payload'
    (shots / f'{slug}-sim.png').write_bytes(png)
    record = dict(slug=slug, title='Demo module', id='org.test.demo',
                  source_sha=hashlib.sha256(blob).hexdigest(), pixel_sha='012345')
    (shots / 'manifest.json').write_text(json.dumps(dict(method='simulated_catalog_selection',
                                                          modules=[record])))
    monkeypatch.setattr(k6_store, 'ROOT', tmp_path)
    monkeypatch.setattr(k6_store, 'TEMPLATES', tmp_path / 'templates')
    return local, shots, record, png


def test_preview_requires_matching_local_bundle_and_binary(tmp_path, monkeypatch):
    local, shots, record, _ = setup_shot(tmp_path, monkeypatch)
    b = k6_store.bundled_sim_screenshot(local, local)
    assert b['src'] == 'sim-catalog:demo-module'
    assert 'not a running module' in b['alt']
    assert k6_store.bundled_sim_screenshot(tmp_path / 'external' / 'demo-module', local) is None
    assert k6_store.bundled_sim_screenshot(local, None) is None
    (local / 'module.bin').write_bytes(b'changed binary')
    assert k6_store.bundled_sim_screenshot(local, local) is None


def test_invalid_or_stale_preview_is_hidden(tmp_path, monkeypatch):
    local, shots, record, _ = setup_shot(tmp_path, monkeypatch)
    manifest_path = shots / 'manifest.json'
    for change in (dict(method='non-simulator'), dict(modules=[]),
                   dict(modules=[dict(record, id='another')])):
        d=json.loads(manifest_path.read_text())
        d.update(change)
        manifest_path.write_text(json.dumps(d))
        assert k6_store.bundled_sim_screenshot(local,local) is None
        manifest_path.write_text(json.dumps(dict(method='simulated_catalog_selection',modules=[record])))
    (shots / 'demo-module-sim.png').unlink()
    assert k6_store.bundled_sim_screenshot(local,local) is None


def test_local_catalog_auto_attaches_preview(tmp_path, monkeypatch):
    local, shots, record, _ = setup_shot(tmp_path, monkeypatch)
    store = k6_store.ModuleStore(config=tmp_path/'missing-catalog.json',cache=tmp_path/'cache')
    repos = store.catalog()
    module = next(r for r in repos if r['path'] == local)
    assert module['screenshots'][0]['src'] == 'sim-catalog:demo-module'
    assert module['title'] == 'Demo module'


def test_committed_simulator_previews_match_catalog_manifest():
    shots=Path(__file__).resolve().parents[1]/'tools/k6_store_templates/static/module-shots'
    # This proof travels with the release, unlike ignored local module bundles.
    if not (shots/'manifest.json').exists():
        import pytest
        pytest.skip('simulator capture not generated in this checkout')
    m=json.loads((shots/'manifest.json').read_text())
    assert m['method']=='simulated_catalog_selection'
    assert m['count']==len(m['modules'])==36
    assert len(set(r['slug'] for r in m['modules']))==36
    assert len(set(r['pixel_sha'] for r in m['modules']))==36
    for item in m['modules']:
        assert item['kind']=='simulated_catalog_selection'
        assert (shots/item['image']).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
