"""Opt-in white flashlight PB7 Inbox breathing: source and waveform contracts."""
from __future__ import annotations
from pathlib import Path
import os
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def duty_us(phase_ms: int) -> int:
    # Exact formula used by the built firmware: 1kHz duty with
    # 4s quadratic envelope, 20% maximum.
    phase_ms%=4000
    ramp=phase_ms if phase_ms<=2000 else 4000-phase_ms
    step=ramp//50
    return (step*step)//8


def test_quadratic_four_second_envelope():
    assert [duty_us(x) for x in (0, 2000, 4000)]==[0,200,0]
    assert duty_us(1000)==duty_us(3000)==50
    assert duty_us(500)==duty_us(3500)==12
    assert all(0<=duty_us(i)<=200 for i in range(0,4001,10))
    assert all(duty_us(t)<=duty_us(t+50) for t in range(0,2000,50))
    assert all(duty_us(t)>=duty_us(t+50) for t in range(2000,4000,50))
    assert duty_us(3999)==0


def test_overlay_uses_pb7_not_lcd_pf7_or_radio_indicators():
    overlay=(ROOT/'firmware/k6-aura/apply-inbox-led-breathe.py').read_text()
    flashlight=(ROOT/'firmware/k6-aura/build/aura-fd6818b-port/src/device/flashlight.rs')
    builder=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert 'GPIOB PB7' in overlay
    assert 'board::set_flashlight_led(self.gpiob, true)' in overlay
    assert 'board::set_flashlight_led(self.gpiob, false)' in overlay
    assert 'if self.on {' in overlay
    assert 'k6_shared_vfo_unread() != 0' in overlay
    assert 'k6_inbox_led_breathe' in overlay
    assert 'flashlight.notification_idle_delay(syst, unread)' in overlay
    assert 'for _ in 0..10' in overlay
    assert 'crate::hal::delay::us(syst, 1000 - on_us)' in overlay
    assert 'set_tx_led(' not in overlay
    assert 'TIM17' in overlay and 'TIM17::ptr()' not in overlay
    assert 'gpiof.bsrr()' not in overlay and 'set_lcd_backlight' not in overlay
    assert 'apply-inbox-led-breathe.py' in builder
    assert '--cfg k6_inbox_led_breathe' in builder
    assert 'Inbox LED breathing requires native Inbox' in builder
    assert flashlight.exists()


def test_opt_in_flag_fails_closed_without_native_inbox():
    cmd=ROOT/'firmware/k6-aura/build-fd6818b.sh'
    r=subprocess.run(['sh',str(cmd)],cwd=ROOT,timeout=30,
      capture_output=True,text=True,env={**os.environ,
          'K6_NATIVE_INBOX':'0','K6_INBOX_LED_BREATHE':'1'})
    assert r.returncode!=0
    assert 'Inbox LED breathing requires native Inbox' in r.stderr


def test_reproducible_builder_remains_isolated():
    script=(ROOT/'tools/k6_inbox_led_breathe_build.sh').read_text()
    assert 'K6_INBOX_LED_BREATHE=1' in script
    assert 'K6_INBOX_SERIAL_TEST=1' in script
    assert '.local/inbox-led-breathe' in script
    assert 'K6_AURA_RESET_GENERATED=1' in script
    assert 'refusing' in script.lower() or 'Refusing' in script
    assert 'tools/k6_inbox_serial_build.sh' not in script
    subprocess.run(['sh','-n',str(ROOT/'tools/k6_inbox_led_breathe_build.sh')],
                   check=True)
