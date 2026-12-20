"""Read-only browser view of a trusted local, unsigned Flux catalog stage.

The web server never compiles request-supplied code, signs modules, opens
a radio, or accepts arbitrary paths. Stage generation is a separate CLI.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile

TARGETS = {
    "k6-fd6818b": {"label": "K6 · FD6818B / SC5260", "abi": "K6M", "loader": 1, "designer": "k6-fd6818b"},
    "k6-fd6818": {"label": "K6 · original FD6818", "abi": "K6M", "loader": 1, "designer": "k6-fd6818"},
    "uv21-v006": {"label": "UV-21 Pro V4", "abi": "U2M", "loader": 2, "designer": "uv21"},
}

def stage_root():
    return Path(os.environ.get("FLUX_PORTABLE_CATALOG_STAGE",
                               str(Path.home()/".cache/flux/portable-catalog"))).expanduser().resolve()

def load_stage(root):
    root=Path(root).resolve()
    m=json.loads((root/"catalog.json").read_text())
    if (m.get("schema")!=1 or m.get("kind")!="flux-unified-source-catalog"
        or any(m.get(k) is not False for k in ("signed","installable","ready_for_radio"))
        or set(m.get("targets",[]))!=set(TARGETS)
        or not isinstance(m.get("modules"),list) or not isinstance(m.get("curated_k6"),list)):
        raise ValueError("invalid unsigned Flux catalog stage")
    modules={r["id"]:r for r in m["modules"]}
    if len(modules)!=len(m["modules"]):
        raise ValueError("duplicate source catalog module")
    products={}
    for r in m.get("products",[]):
        ident,target=r["id"],r["target"]
        t=TARGETS.get(target)
        if (not t or ident not in modules or target not in modules[ident]["targets"]
            or r["module_magic"]!=t["abi"] or r["loader_abi"]!=t["loader"]
            or r["minimum_api_level"]!=modules[ident]["targets"][target]["minimum_api_level"]
            or (ident,target) in products):
            raise ValueError("catalog product is not admitted for target")
        products[ident,target]=r
    return m,products

def catalog_view(root,target):
    if target not in TARGETS:
        raise ValueError("unknown Flux target")
    m,products=load_stage(root)
    rows=[]
    for r in m["modules"]:
        if target in r["targets"]:
            product=products.get((r["id"],target))
            rows.append(dict(id=r["id"],title=r["title"],kind=r["kind"],
                             compatible=True,product=product))
    return rows,m["curated_k6"]

def download(root,target,ident):
    if target not in TARGETS:
        raise KeyError(target)
    m,products=load_stage(root)
    r=products.get((ident,target))
    if not r:
        raise KeyError(ident)
    root=Path(root).resolve()
    path=(root/r["code_file"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("catalog product path is invalid")
    n=r["code_bytes"]
    if type(n) is not int or not 0<n<=12288 or path.stat().st_size!=n:
        raise ValueError("invalid module code length")
    code=path.read_bytes()
    if len(code)!=n or hashlib.sha256(code).hexdigest()!=r["sha256"]:
        raise ValueError("catalog product checksum mismatch")
    entry=r["entry_offset"]
    if type(entry) is not int or not 0<=entry<n or entry%2:
        raise ValueError("invalid entry point")
    receipt=dict(r,code_file="module.code.bin",signed=False,installable=False,
                 ready_for_radio=False,physical_write_allowed=False)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("module.code.bin",code)
        z.writestr("receipt.json",json.dumps(receipt,indent=2)+"\n")
        z.writestr("README.txt","Unsigned target-specific code. Not an installable K6M or U2M image.\n"
                   "Requires reviewed local signing and a compatible loader.\n")
    buf.seek(0)
    return buf
