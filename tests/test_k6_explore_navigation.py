"""Exercise Explore's actual Thumb main loop, keypad matrix, and frame selection."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_k6_i2s import ROOT, START, need_clang, run
from modem import k6mod

HARNESS = r'''
#define k6_main explore_main
#include "SOURCE"
#undef k6_main
static void init_candidates(void *p, void *entries, unsigned cap) {
  ex_t *e=p;
  zero_bytes(e,sizeof *e);
  e->c=entries;
  e->n=3;
  for(unsigned i=0;i<3;i++) {
    e->c[i].hz=146900000u+10000u*i;
    e->c[i].grade='R';
  }
}
static unsigned view_n(const void *p) {return ((const ex_t *)p)->n;}
static void *view(void *p,unsigned i) {
  ex_t *e=p;return i<e->n ? &e->c[i] : 0;
}
static void scan_defaults(void *p) {zero_bytes(p,sizeof(xs_t));}
static int scan_init(void *p,const k6_api_t *api,void *e,uint8_t *mem,unsigned bytes) {
  (void)e;(void)mem;(void)bytes;((xs_t *)p)->api=api;return 0;
}
static int scan_step(void *p) {
  xs_t *s=p;s->api->delay_us(2000);return XS_RUN;
}
static void scan_close(void *p) {(void)p;}
static void init_cw(void *p) {zero_bytes(p,sizeof(cw_t));}
static int feed_cw(void *p,uint32_t ms,int keyed) {(void)p;(void)ms;(void)keyed;return 0;}
static int tone_start(void) {return -1;}
/* The module has no writable globals; use the base say function via the fixed
   address of the emulator's API table, as in the test harness environment. */
static const k6_api_t *base_api(void) {return (const k6_api_t *)0x20008000u;}
static void frame(const km_explore_frame_t *f) {
  char line[48],*p=append(line,"FRAME ");
  p=decimal(p,f->view,1);*p++=' ';
  p=decimal(p,f->selected,1);*p++=' ';
  p=decimal(p,f->count,1);*p++=' ';
  p=decimal(p,f->count ? f->rows[f->selected].hz : 0,1);
  line_end(p);base_api()->say(line);
}
static int handoff(uint32_t hz,uint8_t mode) {
  base_api()->tune(hz,mode);return 0;
}
int k6_main(const k6_api_t *base) {
  k6_api_t api;
  zero_bytes(&api,sizeof api);
  api.level=21;
  api.say=base->say;api.ms=base->ms;api.delay_us=base->delay_us;
  api.scratch=base->scratch;api.fd_read=base->fd_read;api.fd_write=base->fd_write;
  api.rx_hz=base->rx_hz;api.tune=base->tune;api.lcd_flush=base->lcd_flush;api.lcd_text=base->lcd_text;
  api.explore_ex_init=init_candidates;api.explore_ex_view_n=view_n;api.explore_ex_view=view;
  api.explore_xs_defaults=scan_defaults;api.explore_xs_init=scan_init;
  api.explore_xs_step=scan_step;api.explore_xs_close=scan_close;api.explore_xs_resume=scan_close;
  api.lcd_explore_frame=frame;api.vfo_b_tune=handoff;
  api.cw_init=init_cw;api.cw_feed=feed_cw;api.tone_start=tone_start;
#ifdef TEST_SHRINK
  explore_t s;
  zero_bytes(&s,sizeof s);
  init_candidates(&s.candidates,s.entries,EX_CANDIDATES);
  s.selected=2;s.candidates.n=1;
  screen_list(&s,&api);
  s.candidates.n=0;
  screen_list(&s,&api);
  return s.selected;
#else
  return explore_main(&api);
#endif
}
'''

def build(tmp_path, shrink=False):
    src=tmp_path/'nav.c'
    src.write_text(('#define TEST_SHRINK\n' if shrink else '') +
                   HARNESS.replace('SOURCE',str(Path(ROOT)/'c/k6/mod/explore_scan.c')))
    return k6mod.build(str(src))

def exercise(tmp_path, keys, shrink=False):
    code=build(tmp_path,shrink)
    keypad=[(200000+i*150000,260000+i*150000,k) for i,k in enumerate(keys)]
    tunes=[]
    ret,said,_,_=run(START,code=code,level=21,spare=4096,keypad=keypad,lcd={},
                    count=5000000,power_off_us=200000+len(keys)*150000+250000,
                    tune=lambda hz,wide,us:tunes.append((hz,wide)))
    assert ret==0
    frames=[tuple(map(int,line.split()[1:])) for line in said if line.startswith('FRAME ')]
    return frames,tunes

@need_clang
def test_arrows_enter_station_list_without_menu(tmp_path):
    frames,tunes=exercise(tmp_path,'DDUDB')
    assert frames==[(0,0,3,146900000),(1,1,3,146910000),(1,2,3,146920000),
                    (1,1,3,146910000),(1,2,3,146920000)]
    assert tunes==[(146920000,0)]

@need_clang
def test_menu_arrows_clamp_at_both_ends(tmp_path):
    frames,tunes=exercise(tmp_path,'MUUDDDB')
    assert [f[1] for f in frames]==[0,0,0,0,1,2,2]
    assert tunes==[(146920000,0)]

@need_clang
def test_shrinking_and_empty_list_clamp_cursor(tmp_path):
    frames,tunes=exercise(tmp_path,'',shrink=True)
    assert frames==[(1,0,1,146900000),(1,0,0,0)]
    assert not tunes

@need_clang
def test_try_listens_to_arrow_selected_station(tmp_path):
    frames,tunes=exercise(tmp_path,'DAXX')
    assert (1,1,3,146910000) in frames
    assert (2,1,3,146910000) in frames
    assert tunes==[(146910000,1)]
