"""Research Scan API34: virtual keys and snapshots must use safe module checkpoints."""
from pathlib import Path
import ast
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def test_overlay_queue_and_host_stack_screenshot():
    p=ROOT/'firmware/k6-aura/apply-module-remote-ui.py'
    text=p.read_text()
    ast.parse(text)
    assert 'static mut PENDING_SCREEN:Option<Request>=None;' in text
    assert 'module_screen_service_pending()' in text
    assert 'screen_capture(&req,true)' in text
    assert 'if in_module {crate::ui::module_screen_page' in text
    assert 'km_call_host_stack' not in text, "Do not invoke a second host-stack switch from a module callback"
    assert 'if off {reply(&req,&[BUSY]);}' in text
    assert 'm.duration=if req.arg&0x100!=0 {12_000} else {2_500};' in text
    assert 'uart::binary_mode(){return;}' in text

def test_api34_is_append_only():
    header=(ROOT/'c/k6/k6_mod.h').read_text()
    assert header.index('int (*scan_iq)') < header.index('int (*scan_surf)') < header.index('int (*scan_key)')
    script=(ROOT/'firmware/k6-aura/apply-module-remote-ui.py').read_text()
    assert 'level: 34,' in script and 'pub scan_key:' in script


def test_remote_queue_cleared_at_module_boundaries():
    text=(ROOT/'firmware/k6-aura/apply-module-remote-ui.py').read_text()
    assert text.count('crate::cps::live::module_ui_clear();')==2
