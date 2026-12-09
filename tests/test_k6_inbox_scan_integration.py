"""Generated-source guards for combined Scan/Inbox research profile."""
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
OVERLAY=ROOT/'firmware/k6-aura/apply-remote-ui.py'


def test_virtual_provenance_checked_at_dispatch_and_overlay_replay(tmp_path):
    a=tmp_path/'app/mod.rs'; k=tmp_path/'device/keypad.rs'
    a.parent.mkdir();k.parent.mkdir()
    a.write_text('    // key dispatch\n        while let Some(ev) = self.keypad.pop_event() {\n            keys::dispatch(self, syst, ev);\n        }\n')
    k.write_text('    queue: EventQueue,\n            queue: EventQueue::new(),\n    pub fn pop_event(&mut self) -> Option<KeyEvent> {\n        self.queue.pop()\n    }\n')
    cmd=[sys.executable,str(OVERLAY)]
    env={**os.environ,'K6_REMOTE_UI_SOURCE_ROOT':str(tmp_path)}
    subprocess.run(cmd,env=env,check=True)
    app=a.read_text();key=k.read_text()
    assert app.count('Mode::Inbox')==2
    assert 'virtual_event && self.mode == Mode::Inbox' in app
    assert app.index('next_event_is_virtual()') < app.index('let Some(ev) = self.keypad.pop_event()') < app.index('virtual_event &&') < app.index('keys::dispatch(self')
    assert 'self.queue.len != 0' in key and 'self.live_virtual_pending = true;' in key
    assert 'self.live_virtual_pending = false;' in key
    subprocess.run(cmd,env=env,check=True)
    assert a.read_text()==app and k.read_text()==key
    # A known older generated queue must migrate rather than leave false provenance.
    k.write_text(key.replace('self.queue.len != 0 || ','').replace('        self.live_virtual_pending = true;\n',''))
    subprocess.run(cmd,env=env,check=True)
    assert k.read_text()==key


@pytest.mark.parametrize('flags,msg', [({'K6_NATIVE_INBOX':'1'},'Inbox requires Scan DSP'),({'K6_INBOX_TIM17_PWM':'1'},'TIM17 LED PWM needs native Inbox')])
def test_incomplete_profile_refused_before_build(flags,msg):
    env={**os.environ,'K6_SCAN_DSP':'0','K6_LIVE_SERIAL':'0','K6_NATIVE_INBOX':'0','K6_INBOX_TIM17_PWM':'0',**flags}
    r=subprocess.run(['sh',str(ROOT/'firmware/k6-aura/build-fd6818b.sh')],env=env,capture_output=True,text=True)
    assert r.returncode==2 and msg in r.stderr


def test_pwm_release_and_scan_fail_closed():
    led=(ROOT/'firmware/k6-aura/apply-inbox-led-tim17.py').read_text()
    scan=(ROOT/'c/k6/if_scan.c').read_text()
    assert 'app.notification_led_release_for_module();' in led
    assert 'if en & (1 << 18) != 0 { return false; }' in led
    assert 'if(apb&TIM17_CLOCK)return -7' in scan
    assert 'REG(APB)=apb;' in scan
    assert 'Self::led_wr(TIM17 + 0x0c, 0)' in led
