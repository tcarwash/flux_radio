"""Catalog bench visibility is an explicit presentation label, never a delete/install gate."""
from pathlib import Path
import json
import sys
import subprocess
import shutil

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import k6_store

POLICY = Path(__file__).resolve().parents[1]/'config/flux-catalog.json'
BENCH = {'rflimits','rfbaseb','rffskrx','rffsktx','clkget','rxmap','stockfont',
         'rtls','powlab','standbylab','wfilab'}


def test_curated_visibility_excludes_public_modules_but_not_all_wip():
    metadata=json.loads(POLICY.read_text())['local_metadata']
    assert {slug for slug,info in metadata.items() if info.get('audience')=='bench'} == BENCH
    for slug in ('surf','aprs','cardlink','gw','aprs-kiss-rx','ft8rx','midi','flux-tnc'):
        assert metadata[slug].get('audience')!='bench'
    for slug in BENCH:
        before=metadata[slug].copy();before.pop('audience')
        old=k6_store.local_compatibility(before,None)
        new=k6_store.local_compatibility(metadata[slug],None)
        assert new['audience']=='bench'
        assert {k:v for k,v in new.items() if k!='audience'}=={k:v for k,v in old.items() if k!='audience'}


def test_unreviewed_external_modules_do_not_get_automatically_hidden():
    for info in ({},{'status':'wip','summary':'RF diagnostic'},{'audience':'developer'},
                 {'audience':False},{'audience':None}):
        assert k6_store.local_compatibility(info,None)['audience']=='general'


def test_index_hides_only_curated_bench_and_detail_remains_accessible(tmp_path,monkeypatch):
    root=tmp_path/'fake-root';(root/'config').mkdir(parents=True)
    (root/'config/flux-catalog.json').write_text(POLICY.read_text())
    locals=root/'local-modules'
    for name in ('rflimits','gw','cardlink','ft8rx','powlab'):
        path=locals/name;path.mkdir(parents=True)
        (path/'README.md').write_text(f'# {name}\n\nA fixture.\n')
        (path/'manifest.json').write_text(json.dumps({'format':1,'build_id':'abc',
                                                     'library':[],'sha256':{}}))
    monkeypatch.setattr(k6_store,'ROOT',root)
    store=k6_store.ModuleStore(config=tmp_path/'session.json',cache=tmp_path/'cache')
    catalog=store.catalog()
    assert len(catalog)==5
    kind={p['path'].name:p['audience'] for p in catalog}
    assert kind=={'rflimits':'bench','gw':'general','cardlink':'general','ft8rx':'general','powlab':'bench'}
    app=k6_store.create_app(store)
    client=app.test_client()
    home=client.get('/')
    assert home.status_code==200
    html=home.data
    assert b'id="catalog-show-bench"' in html
    assert b'Show 2 developer / bench tools' in html
    assert html.count(b'data-audience="bench"')==2
    assert html.count(b'data-audience="general"')==3
    assert html.count(b'data-audience="bench" data-search=')==2
    # Tests verify that HTML server-renders hidden to avoid a flash of benches.
    assert html.count(b'data-audience="bench" data-search=')==2
    assert html.count(b' data-search=')==5
    assert html.count(b' hidden>') >= 2
    for name in ('rflimits','powlab'):
        item=next(repo for repo in catalog if repo['path'].name==name)
        detail=client.get('/repo/'+item['id'])
        assert detail.status_code==200
        assert b'Bench-only diagnostic' in detail.data
        assert store.by_id(item['id'])['audience']=='bench'
    ordinary=next(repo for repo in catalog if repo['path'].name=='cardlink')
    assert b'Bench-only diagnostic' not in client.get('/repo/'+ordinary['id']).data
    # Visibility does not mutate or remove source configuration or bundles.
    assert not store.config.exists()
    assert all((locals/name/'manifest.json').exists() for name in kind)


def test_catalog_browser_visibility_state_machine():
    node=shutil.which('node')
    if not node: return
    script=Path(__file__).with_name('k6_catalog_bench_visibility.cjs')
    check=subprocess.run([node,str(script)],capture_output=True,text=True,timeout=10)
    assert check.returncode==0, check.stdout+'\n'+check.stderr
    assert 'BENCH VISIBILITY PASS' in check.stdout
