"""Prevent accidental installation of Sotto into the actual 12,800B K6 host."""
import pytest
from tools.k6_sotto_module import require_voice_arena


def test_pga12_research_arena_passes_while_fielded_12800_is_rejected():
    # Measured actual ARM code size after the 20s automatic cap fix.
    assert require_voice_arena(9872,14976,3884)==156
    with pytest.raises(ValueError,match=r'host arena 12800.*1864 scratch.*short by 2068 bytes'):
        require_voice_arena(9872,12800,3884)


def test_historical_baseline_and_optimizations_preserve_minimum_headroom():
    assert require_voice_arena(9800,14976,3884)==228
    with pytest.raises(ValueError,match='Refusing install candidate'):
        require_voice_arena(9900,14976,4080)
    assert require_voice_arena(9872,14976,3884,minimum_margin=100)==156


@pytest.mark.parametrize('mod,arena,req,margin',[
    (0,14976,3884,48),(9872,0,3884,48),(9872,3.14,3884,48),
    (9872,14976,0,48),(9872,14976,3884,-1),(9872,14976,3884,1025),
    (True,14976,3884,48),(9872,True,3884,48),
])
def test_invalid_sizes_are_refused(mod,arena,req,margin):
    with pytest.raises(ValueError,match='Invalid bounded'):
        require_voice_arena(mod,arena,req,minimum_margin=margin)


def test_cli_host_arena_guard_rejects_before_creating_install_artifacts(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    out=tmp_path/'must-not-exist'
    args=[sys.executable,str(root/'tools/k6_sotto_module.py'),
          '--out',str(out),'--host-resources','--gp0-irq-tx',
          '--gp0-pga-code','12','--ram-micro','--host-arena','12800']
    process=subprocess.run(args,cwd=root,text=True,capture_output=True,timeout=40)
    assert process.returncode!=0
    assert 'short by 2064 bytes' in process.stderr
    assert not out.exists()


def test_cli_qualified_host_arena_manifest_is_explicit(tmp_path):
    import subprocess
    import sys
    import json
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    out=tmp_path/'guarded-pga12-offline'
    args=[sys.executable,str(root/'tools/k6_sotto_module.py'),
          '--out',str(out),'--host-resources','--gp0-irq-tx',
          '--gp0-pga-code','12','--ram-micro','--host-arena','14976']
    process=subprocess.run(args,cwd=root,text=True,capture_output=True,timeout=40)
    assert process.returncode==0,process.stderr
    meta=json.loads((out/'manifest.json').read_text())
    assert meta['host_arena_checked_bytes']==14976
    assert meta['host_arena_scratch_upper']==4044
    assert meta['scratch_required']==3884
    assert meta['scratch_margin']==160
    assert (out/'module.bin').stat().st_size==9868


def test_gate_ptt_module_fits_research_arena_with_bass_state():
    from tools.k6_sotto_module import build, SOTTO_LIVE_SCRATCH_REQUIRED, SOTTO_MICRO_SCRATCH_SAVED
    req = SOTTO_LIVE_SCRATCH_REQUIRED - SOTTO_MICRO_SCRATCH_SAVED + 4  # voice_fix() bass state
    for bench_ms in (0, 8000):
        code, _ = build(True, gp0_irq_tx=True, ram_micro=True, gp0_pga_code=31,
                        gate_gain=256, bench_ms=bench_ms, host_arena_bytes=14976)
        margin = require_voice_arena(len(code), 14976, req)
        assert margin >= 48, f'bench_ms={bench_ms} code={len(code)} margin={margin}'
