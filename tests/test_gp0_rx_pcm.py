"""Offline end-to-end GP0 RX pipeline and target regression."""
from pathlib import Path
import shutil
import importlib.util
import os
import sys
import subprocess
import pytest
import numpy as np
from scipy import signal
from modem import aprs

ROOT=Path(__file__).resolve().parents[1]
CC=shutil.which("clang")
SRC=ROOT/"c/k6"
COMMON=ROOT/"c/common"
FIX=ROOT/"tests/c"

@pytest.fixture(scope="module")
def pipeline(tmp_path_factory):
    if not CC:pytest.skip("clang required")
    exe=tmp_path_factory.mktemp("gp0-rx-pcm")/"pipeline"
    subprocess.run([CC,"-std=c11","-O2","-Wall","-Wextra","-Werror",
                    "-I",str(SRC),"-I",str(COMMON),
                    str(SRC/"gp0_rx_stage.c"),str(SRC/"gp0_rx_pcm.c"),
                    str(COMMON/"sample_service.c"),str(COMMON/"sample_capture.c"),
                    str(FIX/"gp0_rx_pcm_pipeline.c"),"-o",str(exe)],check=True)
    return exe

def modeled_packet(pipeline,rate,deviation):
    frame=aprs.frame("N0CALL-1","APRS",">GP0 shared RX pipeline")
    audio,_=aprs.packet_audio([frame],fs=8000,pre_flags=24)
    audio=np.pad(audio,(800,1200))
    up=signal.resample_poly(audio,rate//1000,8)
    phase=np.cumsum(2*np.pi*(16900+deviation*up)/rate)
    # Quantized, idealized density, not an RFIC or physical capture model.
    density=(2*np.rint(24*np.sin(phase))).astype(np.int8)
    density=density[:len(density)//8*8]
    out=np.frombuffer(subprocess.check_output([str(pipeline),str(rate)],input=density.tobytes()),dtype="<i2")
    expected=(len(density)*8000//rate)//64*64
    assert len(out)==expected
    return out,frame

@pytest.mark.parametrize("rate,deviation",[(85000,2500),(89000,1500),(89000,3500)])
def test_legacy_decoder(pipeline,rate,deviation):
    out,frame=modeled_packet(pipeline,rate,deviation)
    assert any(f==frame for _,f in aprs.decode_any(out.astype(float)/32768,8000))

@pytest.fixture(scope="module")
def adaptive_decoder():
    root=os.environ.get("FLUX_PA11_RESEARCH")
    if not root:pytest.skip("set FLUX_PA11_RESEARCH to the PA11 research checkout")
    path=Path(root)/"modem/bell202_clock.py"
    spec=importlib.util.spec_from_file_location("modem.bell202_clock",path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module

@pytest.mark.parametrize("rate,deviation",[(85000,2500),(89000,1500),(89000,3500),(91000,4300)])
def test_adaptive_decoder(pipeline,adaptive_decoder,rate,deviation):
    out,frame=modeled_packet(pipeline,rate,deviation)
    assert any(x["frame"]==frame for x in adaptive_decoder.decode(out.astype(float),8000)["frames"])
