"""Resident Scan re-integration tests; modeled ARM execution, never radio I/O."""
from pathlib import Path
import subprocess
import pytest
from modem import k6mod
from test_k6_i2s import run, need_clang, START
import test_k6_surf as legacy

ROOT = Path(__file__).resolve().parents[1]
K6 = ROOT / 'c/k6'
ARENA = 11776
LCD_RESERVE = 1040

@pytest.fixture(scope='module')
def resident(tmp_path_factory):
    folder = tmp_path_factory.mktemp('resident-surf')
    # Compile actual resident C source as a harness image. The code is in
    # modeled flash, and scratch is sized for the real API34 launcher, not
    # this harness's code. The IQ hook is intentionally absent in this test.
    src = folder/'resident.c'
    src.write_text(f'''#define K6_MODULE_OPT z
#define K6_SCAN_DSP_HOST
#define K6_MODULE_LEVEL 34
#include "{K6 / 'mod/surf.c'}"
#undef k6_main
int k6_main(const k6_api_t *api) {{return k6_scan_surf_main(api,0,0);}}
''')
    code = k6mod.build(str(src))
    launcher = k6mod.build(str(K6/'mod/surf_scan.c'))
    spare = ARENA - LCD_RESERVE - ((len(launcher[0])+24+3)&~3)
    return code, spare

@need_clang
def test_api34_offsets_and_complete_scratch_budget(tmp_path, resident):
    # Pin the API25 prefix and the reserved optional tail to the actual
    # reference 32-bit ABI. Do not change KM_LEVEL in ordinary builds.
    src = tmp_path/'layout.c'
    src.write_text(f'''#include <stddef.h>
#include "{K6 / 'mod/surf_scan.c'}"
_Static_assert(KM_LEVEL == 23,"default ABI ceiling changed");
_Static_assert(offsetof(k6_api_t,fsk_configured)==248,"API24");
_Static_assert(offsetof(k6_api_t,cancel_poll)==252,"API25");
_Static_assert(offsetof(k6_api_t,mode_info)==256,"API26");
_Static_assert(offsetof(k6_api_t,mb_version)==260,"API27");
_Static_assert(offsetof(k6_api_t,resource_open)==288,"API28");
_Static_assert(offsetof(k6_api_t,fsk4800_rx)==304,"API31");
_Static_assert(offsetof(k6_api_t,scan_iq)==308,"API32");
_Static_assert(offsetof(k6_api_t,scan_surf)==312,"API33");
_Static_assert(offsetof(k6_api_t,scan_key)==316,"API34");
_Static_assert(sizeof(km_surf_peak_t)==8,"peak ABI");
_Static_assert(sizeof(k6_if_scan_frame_t)==2692,"frame ABI");
_Static_assert(KM_SURF_HOST_RESERVE+sizeof(iq_ui_t)+sizeof(k6_if_scan_frame_t)<={resident[1]},"arena overflow");
''')
    subprocess.run(['clang', *k6mod.CFLAGS, '-fsyntax-only',str(src)],check=True)
    assert k6mod.source_level(str(K6/'mod/surf_scan.c'))==34
    assert resident[1]>=6876

@need_clang
def test_launcher_refuses_pre_api34_host():
    code=k6mod.build(str(K6/'mod/surf_scan.c'))
    ret, said, _, writes=run(START,code=code,level=25)
    assert ret==-34 and not said and not writes


def run_resident(resident, signals, keys, *, spare=None, power_off_us=None):
    code, room = resident
    model = legacy.Bumpy(signals, [])
    lcd={}
    regs={**START,**legacy.AURA,0x67:model.rssi,0x47:0x6040}
    ret,said,regs,writes=run(regs,code=code,tune=model.tune,level=9,lcd=lcd,
        keypad=keys,spare=room if spare is None else spare,count=3_000_000_000,
        rx_hz=440_600_000,flash={'mem':bytearray(b'\xff'*0x110000)},
        paint=True,power_off_us=power_off_us)
    return ret,said,regs,writes,lcd

@need_clang
def test_resident_requires_entire_peak_prefix_before_rf(resident):
    ret,said,_,writes,lcd=run_resident(resident,[],[],spare=2879)
    assert ret==-4 and not said and not writes and not lcd.get('frames')

@need_clang
def test_resident_waterfall_and_navigation_with_real_scratch(resident):
    sig=[(440_850_000,-80,0,legacy.FOREVER)]
    keys=legacy.taps('2',3_000_000)+legacy.taps('U',4_000_000)+legacy.taps('2',5_000_000)+[(6_000_000,6_300_000,'X')]
    ret,_,regs,_,lcd=run_resident(resident,sig,keys)
    assert ret>=0
    frames=lcd['frames']
    assert ' WF' in legacy.at(frames,3_300_000)['text'][0]
    assert legacy.at(frames,4_300_000)['text'][1].startswith('440.6250 ')
    assert ' WF' not in legacy.at(frames,5_300_000)['text'][0]
    assert all(regs[r]==legacy.AURA[r] for r in (0x13,0x73,0x7e))
    assert lcd['st']['stack']<=600

@need_clang
@pytest.mark.parametrize('case', ['refresh','pulses','hold','monitor'])
def test_resident_preserves_fixed_peak_and_pause_regressions(resident, monkeypatch, case):
    def go(signals,keys,**kwargs):
        assert not kwargs,kwargs
        return run_resident(resident,signals,keys)
    monkeypatch.setattr(legacy,'go',go)
    if case=='refresh': legacy.test_keys_answer_at_once_even_during_a_refresh_sweep()
    elif case=='pulses': legacy.test_a_station_that_pulses_gets_its_caret_from_the_sweep_that_heard_it()
    else: legacy.test_carets_stop_falling_while_the_scan_is_paused('0' if case=='hold' else '*')

@need_clang
def test_missing_draw_page_restores_receiver_and_returns_error(tmp_path,resident):
    src=tmp_path/'missing_draw.c'
    src.write_text(f'''#define K6_MODULE_OPT z
#define K6_SCAN_DSP_HOST
#define K6_MODULE_LEVEL 34
#define K6_SURF_DRAW_PAGE
#pragma clang diagnostic ignored "-Wunused-function"
#include "{K6 / 'mod/surf.c'}"
int k6_scan_draw_overlay(void *state,const uint16_t *glyphs) {{(void)state;(void)glyphs;return -10;}}
#undef k6_main
int k6_main(const k6_api_t *api) {{return k6_scan_surf_main(api,0,0);}}
''')
    code=k6mod.build(str(src))
    ret,_,regs,_,lcd=run_resident((code,resident[1]),[],[])
    assert ret==-10 and not lcd.get('frames')
    assert all(regs[r]==legacy.AURA[r] for r in (0x13,0x73,0x7e))
