"""Mode identity codec and opt-in exact-image checks; all RF is virtual."""
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_live import LiveLink, decode_status
from k6_memory_radio import encode
from k6_memories import channel
from k6_radio_memories import decode_channels

def memory(hz, mode):
    raw = bytearray(encode(channel("MODE TEST", hz / 1e6)))
    struct.pack_into("<I", raw, 16, 0xBF6D0000 | mode)
    return bytes(raw)

def test_live_status_keeps_unavailable_identity():
    data = b"FLIV\x01" + struct.pack("<BBBIIHiBBBB", 0, 1, 4, 146520000,
                                     446000000, 812, -92, 41, 3, 1, 0)
    status = decode_status(data)
    assert status["vfos"][0]["mode"] == "N/A"
    assert status["vfos"][0]["mode_id"] == 41
    assert status["vfos"][1]["mode"] == "CW"

def test_legacy_memory_reader_does_not_export_unknown_as_fm():
    data = memory(146520000,41) + memory(146550000,0) + b"\xff" * (998*32)
    result = decode_channels(data)
    assert len(result["channels"]) == 1
    assert result["channels"][0]["Mode"] == "FM"
    assert "mode ID 41" in result["warnings"][0]

def test_compiled_memory_mode_and_scan(monkeypatch):
    image = os.environ.get("K6_SIM_NATIVE_MODE_IMAGE")
    if not image:
        pytest.skip("set K6_SIM_NATIVE_MODE_IMAGE to matching experimental firmware")
    pytest.importorskip("unicorn")
    from sim.k6emu.__main__ import K6Board
    from test_k6_capability_sim import SimulatedSerial
    import k6_live
    import k6_install
    import time
    from k6_install import InstallError
    board = K6Board(Path(image), collect_mmio=False)
    board.flash_data[0xb000:0xb004] = b"AURA"
    records = memory(146520000,41) + memory(146550000,0)
    board.flash_data[:64] = records
    port = SimulatedSerial(board)
    port.advance(70_000_000)
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep))
    monkeypatch.setattr(k6_install,"time",SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep,time=time.time))
    link = LiveLink(port,timeout=4,initial_seq=0)
    def key(name,seconds=.15):
        board.press_key(name)
        port.sleep(seconds)
        board.press_key(name,False)
        port.sleep(.20)
    def active():
        status=link.status()
        return status,status["vfos"][status["master"]]
    initial, vfo = active()
    assert vfo["mode"] == "FM" and not vfo["memory"]
    key("VM")
    status, row=active()
    assert row["memory"] and row["mode_id"] == 41, status
    # Exercise the physical PTT path using virtual GPIO only.
    board.set_gpio("A",10,0)
    port.sleep(.35)
    assert not link.status()["transmitting"]
    board.set_gpio("A",10,1)
    port.sleep(.15)
    # Remote PTT must also not transmit.
    try:
        link.ptt_hold(b"mode-041")
    except InstallError:
        pass
    else:
        assert not link.status()["transmitting"]
        link.ptt_release(b"mode-041")
    assert not link.status()["transmitting"]
    # Check the VFO backup independently of the scanner's exit path.
    key("VM")
    status,row=active()
    assert not row["memory"] and row["mode"]=="FM",status
    key("VM")
    status,row=active()
    assert row["memory"] and row["mode_id"]==41,status
    key("#",1.2)
    port.sleep(.65)
    status,row=active()
    assert row["memory"] and row["hz"]==146550000 and row["mode"]=="FM",status
    assert link.virtual_key("EXIT")["queued"]
    port.sleep(.6)
    assert link.status()["standby_idle"], "scan EXIT not processed"
    assert link.virtual_key("VM")["queued"]
    port.sleep(.6)
    status,row=active()
    assert not row["memory"] and row["mode"]=="FM", status
    assert bytes(board.flash_data[:64]) == records
