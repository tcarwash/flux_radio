"""Live status, screenshots and keys while a foreground module runs."""
from pathlib import Path
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from k6_install import InstallError, cps_frame
from k6_live import CAPS, READ, STATUS, VIRTUAL_KEY, ERRORS, LiveLink, decode_status
from test_k6_live_control import Port

LIVE = (ROOT / "firmware/k6-aura/live-serial.rs").read_text()
OVERLAY = (ROOT / "firmware/k6-aura/apply-module-live.py").read_text()
BUILDER = (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()


def status(flags):
    return b"FLIV\x01" + struct.pack("<BBBIIHiBBBB", 0, 1, flags, 146520000,
                                     446000000, 812, -92, 0, 0, 1, 0)


def test_status_reports_running_module_and_never_idle():
    s = decode_status(status(64))
    assert s["module_running"] is True and s["standby_idle"] is False
    assert decode_status(status(4))["module_running"] is False


def caps_then(reply):
    def handler(req):
        if req[6] == CAPS:
            return cps_frame(CAPS, req[7], b"\0FLCP\x01" + struct.pack("<I", (1 << 19) | (1 << 20)))
        return reply(req)
    return handler


def test_module_key_refusal_is_explained():
    p = Port(caps_then(lambda r: cps_frame(VIRTUAL_KEY, r[7], b"\x05")))
    with pytest.raises(InstallError, match="reads the keypad itself"):
        LiveLink(p, initial_seq=0).virtual_key("UP")


def test_module_busy_is_explained_for_other_requests():
    p = Port(lambda r: cps_frame(READ, r[7], b"\x04"))
    with pytest.raises(InstallError, match="A module is running"):
        LiveLink(p, initial_seq=0).request(READ, 0)
    assert 4 in ERRORS and 5 in ERRORS


def module_section():
    start = LIVE.index("// Module-time live service")
    return LIVE[start:LIVE.index("// RAM staging is a single bounded exchange")]


def test_module_service_answers_only_passive_requests():
    body = module_section()
    handle = body[body.index("fn module_handle("):body.index("fn module_screen_capture(")]
    arms = [line.strip().split(" ", 1)[0] for line in handle.splitlines()
            if line.startswith("        ") and not line.startswith("         ")
            and "=>" in line]
    assert arms == ["STATUS", "CAPS", "INFO", "SCREENSHOT", "VIRTUAL_KEY", "_"]
    assert "_ => reply(req,&[MODULE_BUSY])" in handle
    assert "status_reply(app,req,false,true)" in handle
    # Never a cable write, tune, PTT or module launch while a module runs.
    for forbidden in ("live_tune", "ptt_hold", "live_queue_module", "norflash", "set_ptt"):
        assert forbidden not in body


def test_module_screenshot_draws_module_screen_not_its_stack():
    body = module_section()
    cap = body[body.index("fn module_screen_capture("):]
    assert "draw_running_module_page" in cap
    assert "MODULE_PAGE_BUFFER_STORAGE" not in cap
    assert "[OK,b'F',b'L',b'S',b'C',1,128,64,8,64]" in cap


def test_module_service_keeps_cancel_and_kiss_semantics():
    body = module_section()
    service = body[body.index("pub fn module_service("):body.index("fn module_handle(")]
    assert "uart::binary_mode()" in service
    assert service.index("cancel.byte(b)") < service.index("decode(&m.tail)")


def test_overlay_is_gated_and_never_runs_while_keyed():
    assert 'python3 "$HERE/apply-module-live.py"' in BUILDER
    assert BUILDER.index("apply-remote-ui.py") < BUILDER.index("apply-module-live.py")
    assert 'CFG = \'#[cfg(all(k6_remote_ui, k6_live_serial, feature = "spilib"))]\'' in OVERLAY
    assert "c.app.is_null() || c.tx" in OVERLAY
    assert "(*addr_of!(MOD_CTX)).tx" in OVERLAY
    assert "module_lcd_stack_top()" in OVERLAY
    # The pulse lives only for the module run.
    assert "crate::cps::live::module_begin();" in OVERLAY
    assert "crate::cps::live::module_end();" in OVERLAY
    # No new module API field or level.
    assert "pub struct K6Api" not in OVERLAY and "level:" not in OVERLAY


def test_virtual_keys_reach_modules_with_identity():
    from k6_live import KEY_NAMES
    assert "return 2 + k as i32;" in OVERLAY
    # SURF scans the keypad itself; it maps key_down's 2 + N to its own key letters.
    surf = (ROOT / "c/k6/mod/surf.c").read_text()
    body = surf[surf.index("static const char VKEYS[21] = {"):]
    body = body[body.index("{") + 1:body.index("}")]
    letters = [x.strip().strip("'") for x in body.split(",")]
    expected = {"STAR": "*", "POUND": "#", "MENU": "M", "EXIT": "X", "UP": "U", "DOWN": "D",
                "VM": "V", "AB": "W", "BAND": "N", "SIDE1": "A", "SIDE2": "B"}
    assert letters == [expected.get(k, k) for k in KEY_NAMES]
    assert "if (!k) k = kp_remote(s);" in surf
    # The pulse is read at least twice before it ends, and never lasts past 2 s.
    assert "m.key_reads<2" in LIVE and "MODULE_KEY_MAX_TICKS:u16=20_000" in LIVE
