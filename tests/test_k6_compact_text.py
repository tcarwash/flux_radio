"""Host pixel parity of the resident compact text renderer."""
from pathlib import Path
import shutil
import sys
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
@pytest.mark.parametrize("optimized", [False, True])
def test_compact_text_pixel_parity(tmp_path, optimized):
    cargo=shutil.which('cargo')
    if not cargo:
        pytest.skip('cargo unavailable')
    src=tmp_path/'src'
    src.mkdir()
    shutil.copyfile(ROOT/'firmware/k6-aura/compact-text.rs',src/'compact_text.rs')
    if optimized:
        generated=tmp_path/'build/aura-fd6818b-port'
        target=generated/'src/ui/compact_text.rs'
        target.parent.mkdir(parents=True)
        shutil.copyfile(src/'compact_text.rs',target)
        subprocess.run([sys.executable,str(ROOT/'firmware/k6-aura/apply-compact-text-draw-opt.py'),str(generated)],check=True)
        shutil.copyfile(target,src/'compact_text.rs')
    shutil.copyfile(ROOT/'tests/data/k6/compact_text_parity.rs',src/'lib.rs')
    (tmp_path/'Cargo.toml').write_text('[package]\nname="flux-compact-text-test"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nembedded-graphics="=0.8.2"\nprofont="=0.7.0"\n')
    result=subprocess.run([cargo,'test','--offline','--quiet'],cwd=tmp_path,
                          capture_output=True,text=True,timeout=120)
    if result.returncode and ('no matching package named' in result.stderr or 'attempting to make an HTTP request' in result.stderr):
        pytest.skip('pinned Rust dependencies not cached')
    assert result.returncode==0,result.stdout+result.stderr
