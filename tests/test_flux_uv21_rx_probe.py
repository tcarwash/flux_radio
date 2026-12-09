"""UV-21 acquisition evidence: strictly observational, never a sample service.

Uses real linked ARM Cortex-M4/USART/ADC/RF code in the pinned emulator.
Board's PA0 is the stock VOX analogue input; do NOT interpret it as PCM.
"""
import os
import subprocess
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_uv21_reference as uv21


def test_evidence_stats_core_nonallocating(tmp_path):
    cc=subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
                       "-I"+str(ROOT),
                       str(ROOT/"tests/c/flux_acquisition_evidence_test.c"),
                       "-o",str(tmp_path/"evidence")],
                       text=True,capture_output=True)
    assert cc.returncode==0,cc.stderr
    run=subprocess.run([str(tmp_path/"evidence")],text=True,
                       capture_output=True,timeout=5)
    assert run.returncode==0,run.stderr
    assert "bounded evidence statistics passed" in run.stdout


def test_uv21_observation_probe_stays_out_of_signed_module_abi_and_rf_services():
    backend=(ROOT/"radios/uv21-reference/flux_rx_probe_uart.h").read_text()
    assert "adc_read(0)" in backend and "MODE_ANALOG" not in backend
    assert "G_CFGR" in backend and "bk_read_reg(0x0b)" in backend
    for absent in ("bk_write_reg(","gpio_mode(","gpio_set(","bk_tune(",
                   "nor_","flash_","tx_on(","tx_pa(","ADC_CTRL2="):
        assert absent not in backend
    overlay=(ROOT/"radios/uv21-reference/lean-overlay.py").read_text()
    assert "flux_uv21_rx_probe_handle(line,n,in_surf)" in overlay
    assert "flux_rx_probe_uart.h" in overlay
    model=(ROOT/"radios/profiles/targets.json").read_text()
    import json
    target=next(x for x in json.loads(model)["targets"] if x["id"]=="uv21")
    assert target["timed_rx_services"]==[]
    assert target["flash_allowed"] is False


def test_native_uv21_rxp_status_snap_and_guarded_bench_evidence():
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("pinned UV-21 source is required")
    img=uv21.build(source)
    # Diagnostic costs flash but doesn't alter source/module RAM ABI.
    assert img["flash_bytes"]<39000
    assert img["ram_remaining_bytes"]>=2048
    script=r"""
import pathlib,subprocess,sys,re
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
from modem import picmod
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={a[2]:int(a[0],16) for line in nm.splitlines()
      if len(a:=line.split())==3}
firmware=picmod.key_image(p.read_bytes(),board.KEY)
b=board.UV21Board(firmware,syms,
  band=[board.Station('carrier',439500000,-72,width_hz=3000)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
info,out=send(b,'rxp ?',want=r'rxp status adc0=vox adc1=battery')
assert info=='rxp status adc0=vox adc1=battery'
assert 'rxp no_pcm=1 no_if=1 no_tone=1' in out or until(b,'rxp no_pcm=1 no_if=1 no_tone=1',2)[0]
bad,_=send(b,'rxp sample',want=r'rxp bad command')
assert bad=='rxp bad command'
# The probe cannot reconfigure GPIO or interfere with RF PA. Check
# the actual MCU ADC channel/sample selection restored after polling.
original_mode=int.from_bytes(b.mu.mem_read(0x48000000,4),'little')
assert original_mode&15==15,hex(original_mode)
before=(bytes(b.mu.mem_read(0x40012410,4)),
        bytes(b.mu.mem_read(0x40012434,4)))
b.serial_in(b'rxp snap\n')
m,out=until(b,r'rxp status samples=NOT_AUDIO',5)
assert m,out[-750:]
lines=[x.strip() for x in out.splitlines() if x.strip().startswith('rxp ')]
assert 'rxp n=32 us_nominal=2000 clock=poll' in lines,lines
assert any(re.fullmatch(r'rxp timing elapsed100us=\d+',x) for x in lines),lines
for label in ('adc0_vox','reg6f_raw','reg0b_raw','rssi_raw'):
    line=next((x for x in lines if x.startswith('rxp '+label+' ')),None)
    assert line,line if line else lines
    m=re.fullmatch(r'rxp \S+ lo=(\d+) hi=(\d+) changes=(\d+)',line)
    assert m,line
    lo,hi,changes=map(int,m.groups())
    assert 0<=lo<=hi<=65535 and 0<=changes<32
assert 'rxp status samples=NOT_AUDIO' in lines
after=(bytes(b.mu.mem_read(0x40012410,4)),
       bytes(b.mu.mem_read(0x40012434,4)))
assert before==after,(before,after)
assert b.mu.mem_read(0x48000000,4)==original_mode.to_bytes(4,'little')
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
assert not b.pins.out(board.B,2) # never toggles speaker amp
# Invalid GPIO analogue-mode prerequisite: do not touch the ADC.
b.mu.mem_write(0x48000000,(original_mode & ~3).to_bytes(4,'little'))
failed,_=send(b,'rxp snap',want=r'rxp bad gpio')
assert failed=='rxp bad gpio'
b.mu.mem_write(0x48000000,original_mode.to_bytes(4,'little'))
# Original signed module loader & designer command still answer.
assert send(b,'um ?',want=r'um abi=2 room=3000')[0].startswith('um abi=2')
assert send(b,'th ?',want=r'th status id=')[0].startswith('th status id=')
"""
    subprocess.run([sys.executable,"-c",script,img["image"]],
                   cwd=source,check=True,timeout=130)


def test_evidence_cli_is_explicit_and_never_replaces_a_report(tmp_path,capsys):
    import flux_uv21_rx_probe as cli
    assert cli.main(["--snap"])==0
    assert "DRY RUN: rxp snap" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["--apply","--snap"])
    with pytest.raises(SystemExit):
        cli.main(["--port","/dev/ttyUSB0"])
    with pytest.raises(SystemExit):
        cli.main(["--output",str(tmp_path/"rec.json")])
    with pytest.raises(ValueError,match="verified"):
        cli.observe("/dev/ttyUSB0",True,"unknown")
    with pytest.raises(ValueError,match="verified"):
        cli.observe("/dev/serial/by-id/path/to/other",True,"unknown")
    for lines in ([],["rxp status samples=NOT_AUDIO"],["rxp bad gpio"]):
        with pytest.raises(ValueError):
            cli.parse_lines(lines,"good")


def test_evidence_probe_usb_transport_predeasserts_line_controls(monkeypatch,tmp_path,capsys):
    import flux_uv21_rx_probe as cli
    from types import SimpleNamespace
    trace=[]
    responses=[
        b"rxp status adc0=vox adc1=battery\r\n",
        b"rxp no_pcm=1 no_if=1 no_tone=1\r\n",
        b"rxp n=32 us_nominal=2000 clock=poll\r\n",
        b"rxp timing elapsed100us=700\r\n",
        b"rxp adc0_vox lo=11 hi=12 changes=1\r\n",
        b"rxp reg6f_raw lo=200 hi=200 changes=0\r\n",
        b"rxp reg0b_raw lo=100 hi=101 changes=5\r\n",
        b"rxp rssi_raw lo=201 hi=218 changes=31\r\n",
        b"rxp status samples=NOT_AUDIO\r\n",
    ]
    class Cable:
        def __init__(self,port,baudrate,timeout,write_timeout):
            assert port is None and baudrate==115200
            self.port=None
            self.rts=True
            self.dtr=True
            trace.append("created")
        def open(self):
            assert self.port.startswith("/dev/serial/by-id/")
            assert self.rts is False and self.dtr is False
            trace.append("opened")
        def reset_input_buffer(self):trace.append("reset")
        def write(self,msg):
            assert msg in (b"rxp ?\n",b"rxp snap\n"),msg
            trace.append(msg)
        def flush(self):trace.append("flush")
        def readline(self):
            if not responses:return b""
            return responses.pop(0)
        def close(self):trace.append("closed")
    monkeypatch.setitem(sys.modules,"serial",SimpleNamespace(Serial=Cable))
    path="/dev/serial/by-id/usb-verified-UV21"
    output=tmp_path/"raw.json"
    assert cli.main(["--apply","--port",path,"--snap",
                     "--label","known-carrier","--output",str(output)])==0
    import json
    data=json.loads(output.read_text())
    assert data["kind"]=="uv21-raw-rx-evidence-v1"
    assert data["label"]=="known-carrier"
    assert not data["pcm_available"] and not data["tone_input_validated"]
    assert data["elapsed_poll_us"]==70000
    assert data["observations"]["rssi_raw"]=={"lo":201,"hi":218,"changes":31}
    assert trace==["created","opened","reset",b"rxp ?\n","flush",
                   b"rxp snap\n","flush","closed"]
    with pytest.raises(SystemExit):
        cli.main(["--apply","--port",path,"--snap","--output",str(output)])
    assert trace.count("opened")==1  # preflight refuses existing file
    with pytest.raises(ValueError):
        cli.parse_lines(["rxp n=32 us_nominal=2000 clock=poll",
                          "rxp status samples=NOT_AUDIO",
                          "rxp adc0_vox lo=100 hi=9 changes=0"],"bad")
