#!/usr/bin/env python3
"""Size-only noinline candidate sweep for the isolated copied Flux K6 host.

Does not change production sources. Compiles candidate overlays using the
same linked Designer+API27 image and restores every generated source.
Preserves working host executable by copying each candidate image aside.
"""
from __future__ import annotations
from pathlib import Path
import os
import subprocess
import json

ROOT=Path("/storage5/dev/aura-inbox-headroom-copy-20261128")
if ROOT.name!="aura-inbox-headroom-copy-20261128":
    raise ValueError("refusing non-isolated path")
BASE=ROOT/"src"
FILES=["app/keys.rs","app/settings_ops.rs","app/keyfn.rs","ui/settings.rs","app/mod.rs"]
ORIGINAL={file:(BASE/file).read_text() for file in FILES}
FLAGS=Path("/tmp/flux-headroom-flags-20261128").read_text().strip()
CFG=FLAGS+" -C llvm-args=-inline-threshold=12"
CASES={
    "keys-dispatch":[("app/keys.rs","pub(super) fn dispatch(")],
    "keys-standby":[("app/keys.rs","fn dispatch_standby(")],
    "keys-settings":[("app/keys.rs","fn dispatch_settings(")],
    "keys-appmenu":[("app/keys.rs","fn dispatch_app_menu(")],
    "keys-all":[("app/keys.rs","pub(super) fn dispatch("),
                ("app/keys.rs","fn dispatch_standby("),
                ("app/keys.rs","fn dispatch_settings("),
                ("app/keys.rs","fn dispatch_app_menu(")],
    "settings-value":[("app/settings_ops.rs","pub fn value_text_for(")],
    "settings-adjust":[("app/settings_ops.rs","pub(super) fn adjust(")],
    "settings-current":[("app/settings_ops.rs","pub(super) fn current_value(")],
    "settings-all":[("app/settings_ops.rs","pub fn value_text_for("),
                   ("app/settings_ops.rs","pub(super) fn adjust("),
                   ("app/settings_ops.rs","pub(super) fn current_value(")],
    "keyfn-invoke":[("app/keyfn.rs","pub(super) fn invoke(")],
}
def load(ops):
    sources=ORIGINAL.copy()
    for file,marker in ops:
        code=sources[file]
        assert code.count(marker)==1,(file,marker,code.count(marker))
        sources[file]=code.replace(marker,"#[inline(never)]\n"+marker,1)
    for file,code in sources.items():
        p=BASE/file
        if p.read_text()!=code:p.write_text(code)
def restore():
    for file,code in ORIGINAL.items():
        p=BASE/file
        if p.read_text()!=code:p.write_text(code)
def main():
    report=[]
    try:
        for name,ops in CASES.items():
            load(ops)
            environ={**os.environ,"RUSTFLAGS":CFG,"CARGO_NET_OFFLINE":"true"}
            cmd=["cargo","build","--offline","--release","--target","thumbv6m-none-eabi",
                 "--features","blowfang-host,fd6818b,lean,spilib,txdog-quiet"]
            result=subprocess.run(cmd,cwd=ROOT,env=environ,capture_output=True,text=True,timeout=95)
            if result.returncode:
                print(name,"FAILED",result.stderr[-1700:],flush=True)
                report.append({"case":name,"failed":True})
                continue
            binpath=Path("/tmp")/f"flux-inbox-nonline-{name}.bin"
            subprocess.run(["llvm-objcopy","-O","binary",
                str(ROOT/"target/thumbv6m-none-eabi/release/aura"),str(binpath)],
                check=True,timeout=15)
            n=binpath.stat().st_size
            report.append({"case":name,"bytes":n,"saved_from_baseline":122132-n})
            print(name,n,"saved",122132-n,flush=True)
    finally:
        restore()
    Path("/tmp/flux-inbox-nonline-sweep.json").write_text(json.dumps(report,indent=2)+"\n")
if __name__=="__main__":main()
