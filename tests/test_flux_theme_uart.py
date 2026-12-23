"""Designer-to-UV-21 RAM preview wire contract, no hardware side effects."""
import json
import sys
from pathlib import Path
import binascii
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from flux_theme_uart import rgb565,command_from_palette,command_from_design,main
from flux_theme_design import DEFAULT_PALETTE,build_design
from k6_feature_packs import THEME_EDITOR_PRESETS


def test_command_uses_seven_semantic_rgb565_roles_with_crc():
    command=command_from_palette(DEFAULT_PALETTE)
    parts=command.split()
    assert parts[:2]==["th","set"]
    assert len(parts[2])==28 and len(parts[3])==4
    expected=[rgb565(DEFAULT_PALETTE[role]) for role in (
        "background","foreground","accent","muted","signal","waterfall","warning")]
    assert bytes.fromhex(parts[2])==b"".join(c.to_bytes(2,"big") for c in expected)
    assert parts[3]==f"{binascii.crc_hqx(bytes.fromhex(parts[2]),0):04x}"
    assert len(command)==40
    doc=build_design(THEME_EDITOR_PRESETS["flux"],DEFAULT_PALETTE,"Custom")
    assert command_from_design(json.dumps(doc).encode())==command
    assert rgb565("#ff0000")==0xf800
    assert rgb565("#00ff00")==0x07e0
    assert rgb565("#0000ff")==0x001f


def test_safe_rejections_and_cli_dry_run(capsys,tmp_path):
    for invalid in [
        {"background":"#000000"},
        {**DEFAULT_PALETTE,"background":"#12"},
        {**DEFAULT_PALETTE,"background":"#e4f3e7"},
        {**DEFAULT_PALETTE,"accent":"#101d25"},
    ]:
        with pytest.raises(ValueError):command_from_palette(invalid)
    doc=build_design(THEME_EDITOR_PRESETS["flux"],DEFAULT_PALETTE,"Demo")
    file=tmp_path/"demo.fluxdesign.json"
    file.write_text(json.dumps(doc))
    assert main([str(file)])==0
    assert "DRY RUN" in capsys.readouterr().out
    with pytest.raises(SystemExit):main(["--apply",str(file)])
    with pytest.raises(SystemExit):main(["--port","/dev/ttyUSB0",str(file)])
    forged={**doc,"native_installable":True}
    with pytest.raises(ValueError):
        command_from_design(json.dumps(forged).encode())


def test_serial_preview_requires_opt_in_and_safe_line_controls(monkeypatch):
    from flux_theme_uart import transmit
    from types import SimpleNamespace
    import sys
    calls=[]
    class Cable:
        def __init__(self,port,baudrate,timeout,write_timeout):
            assert port is None and baudrate==115200
            self.port=None;self.rts=True;self.dtr=True
            calls.append("created")
        def open(self):
            assert self.port=="/dev/test-uv21"
            assert self.rts is False and self.dtr is False
            calls.append("opened")
        def reset_input_buffer(self):calls.append("clear-rx")
        def write(self,packet):
            calls.append(packet)
            assert packet.startswith(b"th set ") and packet.endswith(b"\n")
        def flush(self):calls.append("flushed")
        def readline(self):return b"th ok custom\r\n"
        def close(self):calls.append("closed")
    monkeypatch.setitem(sys.modules,"serial",SimpleNamespace(Serial=Cable))
    command=command_from_palette(DEFAULT_PALETTE)
    assert transmit("/dev/test-uv21",command)=="th ok custom"
    assert calls==["created","opened","clear-rx",(command+"\n").encode(),
                   "flushed","closed"]
    with pytest.raises(ValueError):
        transmit("/dev/test-uv21","um b deadbeef")
    assert calls.count("opened")==1
