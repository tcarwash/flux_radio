import hashlib
import io
import json
import zipfile
from pathlib import Path
import pytest
import flux_catalog_web as web
import k6_store


@pytest.fixture
def stage(tmp_path,monkeypatch):
    monkeypatch.setenv("FLUX_PORTABLE_CATALOG_STAGE",str(tmp_path))
    code=b"\x2a\x20\x70\x47"
    (tmp_path/"code.bin").write_bytes(code)
    targets={t:dict(minimum_api_level=1 if v["abi"]=="U2M" else 2) for t,v in web.TARGETS.items()}
    m=dict(schema=1,kind="flux-unified-source-catalog",targets=list(targets),
           signed=False,installable=False,ready_for_radio=False,
           modules=[dict(id="shared:demo",title="Demo RX",kind="shared-source",targets=targets),
                    dict(id="uv21:only",title="UV21 only",kind="native-diagnostic",
                         targets={"uv21-v006":targets["uv21-v006"]})],
           curated_k6=[dict(title="Full K6 app",source_id="app",uv21_state="needs-adapter",
                            uv21_blocker="audio",related_shared_module=None,required_packs=[],
                            k6_catalog_status="tested")],
           products=[])
    for target in targets:
        t=web.TARGETS[target]
        m["products"].append(dict(id="shared:demo",target=target,module_magic=t["abi"],
                                  loader_abi=t["loader"],minimum_api_level=targets[target]["minimum_api_level"],
                                  code_file="code.bin",code_bytes=len(code),sha256=hashlib.sha256(code).hexdigest(),
                                  entry_offset=0))
    (tmp_path/"catalog.json").write_text(json.dumps(m))
    return tmp_path,m


def test_manifest_rejects_wrong_abi_or_escape(stage):
    root,m=stage
    m["products"][0]["module_magic"]="U2M"
    (root/"catalog.json").write_text(json.dumps(m))
    with pytest.raises(ValueError,match="not admitted"):
        web.load_stage(root)
    m["products"][0]["module_magic"]="K6M"
    m["products"][0]["code_file"]="../outside.bin"
    (root/"catalog.json").write_text(json.dumps(m))
    with pytest.raises(ValueError,match="path"):
        web.download(root,"k6-fd6818b","shared:demo")
