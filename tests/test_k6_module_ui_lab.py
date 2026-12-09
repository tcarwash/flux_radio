"""K6 module UI harness: fail closed before touching a live radio.

Physical integration performed separately on the authorized FD6818B
AIOC. These tests never open any serial port.
"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/k6_module_ui_lab.py"


def invoke(*args):
    return subprocess.run([sys.executable,str(TOOL),*args],
                          capture_output=True,text=True,timeout=15)


def test_help_is_safe_and_describes_opt_in_for_unqualified_modules():
    result=invoke("--help")
    assert result.returncode==0
    assert "--allow-other-slot" in result.stdout
    assert "--attach" in result.stdout


def test_non_surf_slot_refused_before_any_serial_open():
    result=invoke("--port","/dev/serial/by-id/usb-AIOC_All-In-One-Cable_2bbaa2ec-if04",
                  "--slot","26","--keys","1")
    assert result.returncode!=0
    assert "Refusing unqualified module slot" in result.stderr


def test_remote_ptt_and_invalid_keys_rejected_without_opening_radio():
    for forbidden in ("PTT","REBOOT","KEYBOARD","CTRL-C"):
        result=invoke("--port","/dev/ttyCANARY-not-a-real-radio",
                      "--slot","27","--keys",forbidden)
        assert result.returncode!=0
        assert "Refusing invalid logical key" in result.stderr
        assert "No such file" not in result.stderr


def test_bounded_key_and_timeout_checks_precede_radio_open():
    for fields in (("--max-seconds","200"),("--delay","0"),
                   ("--slot","33"),("--keys",",".join(["1"]*31))):
        result=invoke("--port","/dev/ttyCANARY-not-a-real-radio",*fields)
        assert result.returncode!=0
        assert "Invalid bounded module run" in result.stderr


def test_exit_and_standby_checks_remain_fail_closed_in_source():
    source=TOOL.read_text()
    assert 'link.virtual_key("EXIT")' in source
    assert 'state["standby_idle"] and not state["transmitting"]' in source
    assert 'radio_module_completion_event_seen":False' in source
    assert 'MODULE_COMPLETION' in source
    assert 'return 0 if a.attach or (done and returned and ret_code is not None and ret_code>=0) else 2' in source


def test_module_ui_return_code_cannot_be_replaced_by_standby(monkeypatch,tmp_path):
    """A screenshot and idle radio do not turn a -4 SURF allocation failure green."""
    import contextlib
    import struct
    import k6_module_ui_lab as lab
    from k6_live import RUN_EVENT
    class FakePort:
        def __enter__(self):return self
        def __exit__(self,*a):pass
    class Link:
        seq=7
        def __init__(self,*a,**k):pass
        def capabilities(self):return {'features':['module_ui']}
        def status(self):return {'standby_idle':True,'sleeping':False,'transmitting':False}
        def request(self,*a):return b''
        def track_ui_run(self,seq):assert seq==7
        def virtual_key(self,key):return {'key':key,'queued':True}
        def screenshot(self):return bytes(1024)
        def take_ui_run_events(self,seq):
            return [(RUN_EVENT,seq,b'\x01'+struct.pack('<BiBi',27,9620,1,-4))]
    monkeypatch.setattr(lab,'LiveLink',Link)
    monkeypatch.setattr(lab,'open_port',lambda _:FakePort())
    monkeypatch.setattr(lab,'serial_lock',lambda _:contextlib.nullcontext())
    monkeypatch.setattr(sys,'argv',['k6_module_ui_lab.py','--port','test-fake',
                                     '--slot','27','--keys','',
                                     '--out',str(tmp_path)])
    assert lab.main()==2
    assert (tmp_path/'frame-00-start.png').is_file()
