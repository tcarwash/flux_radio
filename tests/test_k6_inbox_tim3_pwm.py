"""TIM3_CH4 PB7 hardware PWM regression guards: ownership and duty contract."""
from pathlib import Path
import os
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def duty(phase_ms:int)->int:
    ms=phase_ms%4000
    ramp=ms if ms<=2000 else 4000-ms
    step=ramp//50
    return (step*step)//8

def test_four_second_quadratic_twenty_percent_peak():
    assert duty(0)==duty(4000)==0
    assert duty(2000)==200
    assert duty(1000)==duty(3000)==50
    assert all(0<=duty(t)<=200 for t in range(0,4001,10))
    assert all(duty(t)<=duty(t+50) for t in range(0,2000,50))
    assert all(duty(t)>=duty(t+50) for t in range(2000,4000,50))

def test_new_hardware_uses_pb7_tim3_and_preserves_safety():
    py=(ROOT/'firmware/k6-aura/apply-inbox-led-hwpwm.py').read_text()
    assert 'TIM3_CH4' in py and 'PB7' in py
    assert '0x4000_0400' in py
    assert '0x4002_101C' in py
    assert '(10 << 28)' in py
    assert 'Self::led_wr(TIM3 + 0x40, 0)' in py
    assert 'Self::led_wr(0x4000_0440, duty)' in py
    assert 'if en & (1 << 1) != 0 { return false; }' in py
    assert 'app.notification_led_release_for_module();' in py
    assert 'self.led_pwm_stop();' in py
    assert 'let duty = (step * step) / 8;' in py
    assert 'crate::hal::delay::ms(syst, 10);' in py
    assert 'set_tx_led(' not in py
    assert 'gpiof.bsrr()' not in py and 'lcd_backlight' not in py
    assert 'TIM17' not in py and 'DMA1' not in py and 'NVIC' not in py

def test_test_image_gates_without_native_inbox():
    sh=ROOT/'firmware/k6-aura/build-fd6818b.sh'
    r=subprocess.run(['sh',str(sh)],cwd=ROOT,capture_output=True,text=True,
        timeout=25,env={**os.environ,
                        'K6_NATIVE_INBOX':'0',
                        'K6_INBOX_TIM3_PWM':'1',
                        'K6_INBOX_LED_BREATHE':'0'})
    assert r.returncode!=0
    assert 'TIM3 LED PWM needs native Inbox' in r.stderr

def test_test_image_gates_mixed_software_hardware_modes():
    sh=ROOT/'firmware/k6-aura/build-fd6818b.sh'
    r=subprocess.run(['sh',str(sh)],cwd=ROOT,capture_output=True,text=True,
        timeout=25,env={**os.environ,
                        'K6_NATIVE_INBOX':'1',
                        'K6_INBOX_TIM17_PWM':'0',
                        'K6_INBOX_TIM3_PWM':'1',
                        'K6_INBOX_LED_BREATHE':'1',
                        'K6_DESIGNER_SERVICE':'1',
                        'K6_INBOX_HEADROOM':'1',
                        'K6_MODE_REGISTRY':'1',
                        'K6_PACKET_MAILBOX':'1',
                        'K6_RAM0':'stack',
                        'K6_FONT_SUBSET':'1',
                        'K6_NATIVE_FM':'0',
                        'K6_OTA_SERVICE':'0',
                        'K6_SOTTO_SERVICE':'0'})
    assert r.returncode!=0
    assert 'TIM3 LED PWM needs native Inbox' in r.stderr

def test_builder_is_explicit_and_isolated():
    p=ROOT/'tools/k6_inbox_tim3_pwm_build.sh'
    t=p.read_text()
    assert 'K6_INBOX_TIM3_PWM=1' in t
    assert 'K6_INBOX_LED_BREATHE=0' in t
    assert '.local/inbox-tim3-pwm' in t
    assert 'K6_AURA_RESET_GENERATED=1' in t
    assert 'Refusing to reset an Aura branch' in t
    subprocess.run(['sh','-n',str(p)],check=True)
