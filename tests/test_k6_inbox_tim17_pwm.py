"""TIM17/PB7 AF2 hardware Inbox breathing source and safety regressions."""
from pathlib import Path
import os
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def duty(phase:int)->int:
    ms=phase%4000
    ramp=ms if ms<=2000 else 4000-ms
    step=ramp//50
    return (step*step)//8

def test_20_percent_four_second_quadratic():
    assert [duty(x) for x in (0,1000,2000,3000,4000)]==[0,50,200,50,0]
    assert all(0<=duty(x)<=200 for x in range(0,4001,10))
    assert all(duty(i)<=duty(i+50) for i in range(0,2000,50))
    assert all(duty(i)>=duty(i+50) for i in range(2000,4000,50))

def test_physically_proven_af2_tim17_complementary_pwm():
    t=(ROOT/'firmware/k6-aura/apply-inbox-led-tim17.py').read_text()
    assert 'k6_inbox_tim17_pwm' in t
    assert 'TIM17_CH1N' in t and 'PB7 AF2' in t
    assert '0x4001_4800' in t and '0x4002_1018' in t
    assert '0x4002_100C' in t
    assert 'Self::led_wr(TIM17 + 0x18, (6 << 4) | (1 << 3))' in t
    assert 'Self::led_wr(TIM17 + 0x20, 1 << 2)' in t
    assert 'Self::led_wr(TIM17 + 0x44, 1 << 15)' in t
    assert 'Self::led_wr(0x4001_4834, duty)' in t
    assert 'if en & (1 << 18) != 0 { return false; }' in t
    assert '(2 << 28)' in t
    assert 'self.led_pwm_stop()' in t
    assert 'app.notification_led_release_for_module();' in t
    assert 'set_tx_led(' not in t and 'gpiof.bsrr()' not in t
    assert 'TIM3_CH4' not in t and 'NVIC' not in t and 'DMA1' not in t

def test_build_guard_requires_native_inbox_and_excludes_two_other_led_modes():
    shell=ROOT/'firmware/k6-aura/build-fd6818b.sh'
    for native,sw,tim3 in [('0','0','0'),('1','1','0'),('1','0','1')]:
        r=subprocess.run(['sh',str(shell)],cwd=ROOT,text=True,capture_output=True,
                         timeout=30,env={**os.environ,
                            'K6_NATIVE_INBOX':native,'K6_INBOX_TIM17_PWM':'1',
                            'K6_INBOX_LED_BREATHE':sw,'K6_INBOX_TIM3_PWM':tim3,
                            'K6_DESIGNER_SERVICE':'1','K6_INBOX_HEADROOM':'1',
                            'K6_MODE_REGISTRY':'1','K6_PACKET_MAILBOX':'1',
                            'K6_RAM0':'stack','K6_FONT_SUBSET':'1',
                            'K6_NATIVE_FM':'0','K6_OTA_SERVICE':'0',
                            'K6_SOTTO_SERVICE':'0'})
        assert r.returncode!=0
        assert 'TIM17 LED PWM needs native Inbox' in r.stderr

def test_offline_builder_isolated_and_explicit():
    t=(ROOT/'tools/k6_inbox_tim17_pwm_build.sh').read_text()
    assert 'K6_INBOX_TIM17_PWM=1' in t
    assert 'K6_INBOX_LED_BREATHE=0 K6_INBOX_TIM3_PWM=0' in t
    assert '.local/inbox-tim17-pwm' in t
    assert 'K6_AURA_RESET_GENERATED=1' in t
    assert 'Refusing to reset an Aura branch' in t
    subprocess.run(['sh','-n',str(ROOT/'tools/k6_inbox_tim17_pwm_build.sh')],check=True)
