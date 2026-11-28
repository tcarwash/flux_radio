"""New local-only Nim game on the actual Cortex-M0 module emulator LCD/keypad."""
import os
import sys
import pytest

sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from test_k6_i2s import START,need_clang,run
from modem import k6mod

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC=os.path.join(ROOT,'c','k6','mod','arcade_nim.c')


def taps(seq, t0=500_000, gap=340_000, held=110_000):
    return [(t0+i*gap,t0+i*gap+held,k) for i,k in enumerate(seq)]


def play(keys,*,level=6, power_off_us=None):
    code,entry=k6mod.build(SRC)
    lcd,tx={},{}
    ret,said,regs,writes=run({**START,0x47:0x6140},code=(code,entry),level=level,
                              lcd=lcd,keypad=taps(keys),keys=[(a,b) for a,b,_ in taps(keys)],spare=6000,
                              tx=tx, count=160_000_000,paint=True,power_off_us=power_off_us)
    return ret,said,regs,writes,lcd,tx


@need_clang
def test_arcade_module_compiles_and_fits_unmodified_compact_api6():
    code,entry=k6mod.build(SRC)
    assert entry==16 and k6mod.source_level(SRC)==6
    assert len(code)<3000
    assert len(code)+48+1040 < 11776
    assert b'ARCADE NIM' in code


@need_clang
def test_five_local_turns_render_and_finish_without_rf_or_spi():
    ret,said,regs,writes,lcd,tx=play('3M2M3M2M2MX')
    assert ret==1
    assert sum(line.startswith('arcade P') for line in said)==5
    assert said[-1]=='arcade nim local exit'
    assert 'arcade nim local winner' in said
    frames=lcd['frames']
    assert any('P1 TURN' in f['text'][1] for f in frames)
    assert any('P2 TURN' in f['text'][1] for f in frames)
    assert any('PLAYER 1 WINS!' in f['text'][1] for f in frames)
    assert any(f['text'][2]=='............' for f in frames)
    assert all(all(len(line)<=21 for line in f['text']) for f in frames)
    assert 'log' not in tx and 'w' not in tx
    assert not any(reg==0x5F for reg,value in writes)
    assert regs[0x47]==0x6140
    assert lcd['st']['stack'] < 1152


@need_clang
def test_game_rejects_too_many_stones_and_does_not_auto_commit_choice():
    ret,said,regs,writes,lcd,tx=play('3M2M3M2M3'+'2MX')
    assert ret==1
    assert sum(line.startswith('arcade P') for line in said)==5
    assert any('TOO MANY STONES' in f['text'][4] for f in lcd['frames'])
    # Only MENU changes the remaining stones; a numeric button selects.
    frames=lcd['frames']
    assert any('TAKE 3' in f['text'][3] and 'STONES 12' in f['text'][1] for f in frames)
    assert all('tx_on' not in line for line in said)


@need_clang
def test_winner_can_restart_and_exit_without_reentering_tx():
    ret,said,regs,writes,lcd,tx=play('3M2M3M2M2MMX')
    assert ret==0
    assert 'arcade nim local winner' in said
    assert any('NEW LOCAL GAME' in f['text'][4] for f in lcd['frames'])
    assert lcd['frames'][-1]['text'][1].startswith('P1 TURN')
    assert 'log' not in tx


@need_clang
def test_unavailable_api_refuses_before_starting_game():
    code,entry=k6mod.build(SRC)
    ret,said,regs,writes=run({**START},code=(code,entry),level=5,count=200000)
    assert ret==-3
    assert not said


def test_arcade_catalog_policy_is_explicit_experimental_local_only():
    import json
    from pathlib import Path
    policy=json.loads((Path(ROOT)/'config/flux-catalog.json').read_text())['local_metadata']['arcade-nim']
    assert policy['status']=='experimental'
    assert policy['expected_api']==6
    assert policy['source_module']=='arcade_nim'
    assert policy['required_packs']==[]
    assert 'no RF multiplayer' in policy['summary']


def test_catalog_button_guide_mentions_nim_without_rf_promise():
    from pathlib import Path
    html=(Path(ROOT)/'tools/k6_store_templates/button_guide.html').read_text()
    assert 'id="arcade-nim"' in html
    assert 'RF multiplayer is not implemented' in html
    assert 'Start with 12 stones' in html
