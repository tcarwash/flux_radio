"""Running-module emulator shots attach only to byte-identical local bundles."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_store
from test_k6_catalog_sim_screenshots import setup_shot

SHOTS = Path(__file__).resolve().parents[1] / 'tools/k6_store_templates/static/module-shots'


def add_run_shot(shots, record):
    (shots / f"{record['slug']}-run.png").write_bytes(b'\x89PNG\r\n\x1a\nrun')
    run = dict(record, kind='simulated_module_run', outcome='running', captured_ms=5000)
    (shots / 'run-manifest.json').write_text(json.dumps(dict(method='simulated_module_run', modules=[run])))
    return run


def test_run_shot_comes_first_and_is_labelled(tmp_path, monkeypatch):
    local, shots, record, _ = setup_shot(tmp_path, monkeypatch)
    add_run_shot(shots, record)
    shot = k6_store.bundled_run_screenshot(local, local)
    assert shot['src'] == 'sim-run:demo-module' and 'running' in shot['alt']
    store = k6_store.ModuleStore(config=tmp_path / 'missing.json', cache=tmp_path / 'cache')
    module = next(r for r in store.catalog() if r['path'] == local)
    assert [s['src'] for s in module['screenshots'][:2]] == ['sim-run:demo-module', 'sim-catalog:demo-module']
    app = k6_store.create_app(store) if hasattr(k6_store, 'create_app') else None
    if app is not None:
        with app.test_request_context():
            helpers = {}
            for fn in app.template_context_processors[None]:
                helpers.update(fn())
            assert helpers['screenshot_label']('sim-run:demo-module', 'X') == 'EMULATOR · MODULE RUNNING'
            assert helpers['screenshot_label']('sim-catalog:demo-module', 'X') == 'SIMULATED ON-RADIO CATALOG'
            assert helpers['screenshot_label']('shot.png', 'X') == 'X'
            assert helpers['screenshot_url'](module, 'sim-run:demo-module').endswith('module-shots/demo-module-run.png')


def test_stale_or_wrong_method_run_shot_is_hidden(tmp_path, monkeypatch):
    local, shots, record, _ = setup_shot(tmp_path, monkeypatch)
    run = add_run_shot(shots, record)
    path = shots / 'run-manifest.json'
    path.write_text(json.dumps(dict(method='simulated_catalog_selection', modules=[run])))
    assert k6_store.bundled_run_screenshot(local, local) is None
    path.write_text(json.dumps(dict(method='simulated_module_run', modules=[dict(run, source_sha='0' * 64)])))
    assert k6_store.bundled_run_screenshot(local, local) is None
    path.write_text(json.dumps(dict(method='simulated_module_run', modules=[run])))
    (local / 'module.bin').write_bytes(b'rebuilt')
    assert k6_store.bundled_run_screenshot(local, local) is None
    assert k6_store.bundled_run_screenshot(tmp_path / 'other' / 'demo-module', local) is None


def test_committed_run_shots_match_manifest():
    if not (SHOTS / 'run-manifest.json').exists():
        pytest.skip('module run capture not generated in this checkout')
    m = json.loads((SHOTS / 'run-manifest.json').read_text())
    assert m['method'] == 'simulated_module_run'
    assert m['count'] == len(m['modules']) > 0
    slugs = [r['slug'] for r in m['modules']]
    assert len(set(slugs)) == len(slugs)
    assert not set(slugs) & {r['slug'] for r in m['skipped']}
    for r in m['modules']:
        assert r['image'] == f"{r['slug']}-run.png" and (SHOTS / r['image']).is_file()
        assert r['kind'] == 'simulated_module_run' and len(r['source_sha']) == 64
        assert r['captured_ms'] > 0
    for png in SHOTS.glob('*-run.png'):
        assert png.name[:-8] in slugs, f'orphan run screenshot {png.name}'
