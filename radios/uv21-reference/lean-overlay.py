"""Apply the no-DV variant to a disposable copy of the pinned upstream sources."""
from pathlib import Path

def replace(path, old, new):
    s = path.read_text()
    if s.count(old) != 1:
        raise ValueError(f"unexpected upstream anchor: {path}: {old[:70]}")
    path.write_text(s.replace(old, new, 1))

def apply(root):
    root = Path(root)
    base = root / "radios/uv21/base"
    surf = base / "surf.c"
    replace(surf, '#include "hw.h"', '#include "hw.h"\n#include "rf_rx.h"\n#include "flux_panel.h"\n#include "flux_module_ui2.h"\n#include "flux_module_fsk3.h"\n#include "wdt.h"\nstatic uint8_t status_requested;')
    # U2M level 2 appends four screen/key callbacks; level 3 appends key identity,
    # RGB565 row blit, guarded TX + configurable FSK, and KUL2 PXK6 card store.
    # Every older API-1/API-2 byte offset and the ABI/signing format stay unchanged.
    mod_api = root / "radios/uv21/mod/uv21_mod.h"
    replace(mod_api, '#define UM_LEVEL 1', '#define UM_LEVEL 3')
    replace(mod_api, '  int (*front_end)(int step);                   /* the receive band switch\'s mode (0 asks) */',
            '  int (*front_end)(int step);                   /* the receive band switch\'s mode (0 asks) */\n'
            '  void (*lcd_text)(unsigned line,const char *value); /* API 2 */\n'
            '  void (*lcd_bar)(unsigned line,uint32_t done,uint32_t total);\n'
            '  int (*lcd_flush)(void);\n'
            '  int (*key_poll)(void);\n'
            '  int (*key_identity)(void); /* API 3 */\n'
            '  int (*lcd_rgb565_row)(unsigned x,unsigned y,const uint16_t *px,unsigned w);\n'
            '  int (*tx_on)(uint32_t max_ms);\n'
            '  void (*tx_off)(void);\n'
            '  int (*fsk_configured)(uint32_t op,uint16_t *words,uint32_t n,uint32_t cfg);\n'
            '  int (*card_count)(void);\n'
            '  int (*card_read_slot)(unsigned slot,uint8_t *dst,uint32_t cap,uint32_t *out_bytes);\n'
            '  int (*card_store)(const uint8_t *record,uint32_t bytes);')
    replace(surf, 'static int mod_fd_write(uint8_t reg, uint16_t v) {\n  bk_write_reg(reg, v);\n  return 0;                               /* (the gate masks; nothing is refused) */\n}',
            'static int mod_fd_write(uint8_t reg, uint16_t v) {\n'
            '  if (flux_uv21_txdog_armed()) return -1;\n'
            '  bk_write_reg(reg, v);\n'
            '  return 0;\n'
            '}')
    replace(surf, '                                tune, rx_hz, ms, front_end};',
            '                                tune, rx_hz, ms, front_end,\n'
            '                                flux_uv21_mod_ui_text,flux_uv21_mod_ui_bar,\n'
            '                                flux_uv21_mod_ui_flush,flux_uv21_mod_key_poll,\n'
            '                                flux_uv21_mod_key_identity,flux_uv21_mod_ui_rgb565_row,\n'
            '                                flux_uv21_mod_tx_on,flux_uv21_mod_tx_off,\n'
            '                                flux_uv21_mod_fsk_configured,flux_uv21_mod_card_count,\n'
            '                                flux_uv21_mod_card_read_slot,flux_uv21_mod_card_store};')
    replace(surf,
            '  uint32_t v = (raw >> 4) & 0xFFu;',
            '  /* Flux owns the factory threshold interpretation. */')
    replace(surf,
            '  return v > t[5] ? 4 : v > t[4] ? 3 : v > t[3] ? 2 : v > t[2] ? 1 : 0;',
            '  return flux_rx_battery_bars(raw, t, 6);')
    replace(surf, 'static void tune(uint32_t hz, int wide) { bk_tune(hz, wide); }',
            'static void tune(uint32_t hz, int wide) { flux_uv21_mod_fsk3_set_hz(hz); flux_rf_tune_rx(0,hz,wide ? FLUX_RF_WIDE : FLUX_RF_NARROW); }')
    replace(surf, 'static uint32_t wake_now(void) { return api_p ? api_p->wake_hz : wake_hz; }', '')
    replace(surf, '''    if (e.key == K_0 && e.kind == KEV_LONG) {          /* the sotto receiver, where the wake is */
      umod_request_sotto(wake_now(), SOTTO_LISTEN_S);
      continue;
    }
''', '''    if (e.key == K_0 && e.kind == KEV_LONG) {
      status_requested=1;
      return 0;
    }
''')
    replace(surf, 'umod_service() || umod_sotto_requested()', 'umod_service() || status_requested')
    replace(surf, '    sotto_say_last();\n', '')
    replace(surf, '  uint32_t hz, listen_s;\n', '')
    # A module request may arrive while the native Flux front page owns the
    # display. Enter the existing module session *before* starting SURF so
    # the first 'um b' receives its acknowledgment without a race.
    replace(surf, '  px_open = 0;\n  uv_api_t api =',
            '  px_open = 0;\n'
            '  while (umod_pending()) {\n'
            '    int reopen = flux_uv21_catalog_requested();\n'
            '    home_hz = start_hz;\n'
            '    umod_run_session(&um_api, surf_check_power_off);\n'
            '    if (!reopen) return start_hz;\n'
            '    start_hz = flux_uv21_home(start_hz);\n'
            '  }\n'
            '#if !FLUX_WITH_SURF\n'
            '  (void)status_requested;(void)wake_hz;\n'
            '  return start_hz;\n'
            '#else\n'
            '  uv_api_t api =')
    replace(surf, 'static uv_api_t *volatile api_p;',
            '#if FLUX_WITH_SURF\nstatic uv_api_t *volatile api_p;\n#endif')
    replace(surf, '#include "../surf/uv21_surf.h"',
            '#if FLUX_WITH_SURF\n#include "../surf/uv21_surf.h"\n#endif')
    replace(surf, '  return cen;\n}',
            '  return cen;\n#endif\n}')

    replace(surf, 'void surf_check_power_off(void) {',
            'void surf_check_power_off(void) {\n  flux_uv21_wdt_kick();')
    start_c = base / "start.c"
    replace(start_c, '#include "hw.h"', '#include "hw.h"\n#include "wdt.h"')
    replace(start_c, 'void Fault(void) { base_reset_mcu(); }',
            'void Fault(void) { flux_uv21_txdog_disarm(); base_reset_mcu(); }')
    # module session has exclusive use of the arena. No recursive SURF.
    replace(surf, 'uint32_t surf_run(uint32_t start_hz) {',
            'void flux_uv21_live_session(uint32_t hz) {\n'
            '  int mode = front_end(0);\n'
            '  home_hz = hz;\n'
            '  umod_run_session(&um_api, surf_check_power_off);\n'
            '  front_end(mode - front_end(0));\n'
            '}\n'
            'uint32_t surf_run(uint32_t start_hz) {')

    replace(surf, '  if (umod_pending()) {\n    home_hz = cen ? cen : start_hz;',
            '  if (umod_pending()) {\n    status_requested=0;\n'
            '    home_hz = cen ? cen : start_hz;')
    s = surf.read_text()
    a = s.index('  if (umod_take_sotto(')
    b = s.index('  wake_hz = api.wake_hz;', a)
    surf.write_text(s[:a] + '''  if (status_requested) {
    status_requested=0;
    cen = flux_uv21_home(cen ? cen : start_hz);
  }
''' + s[b:])
    # The stock setting is only 0-4 (always, 5, 10, 15, 20 seconds).
    # Keep SPI flash read-only and use a longer RAM-only Flux default.
    main = base / "main.c"
    replace(main, '#include "hw.h"', '#include "hw.h"\n#include "flux_panel.h"\n#include "wdt.h"')
    replace(main, '  uptime_init();', '  uptime_init();\n  flux_uv21_wdt_init();')
    replace(main, '  surf_backlight_time = nor_read_backlight_setting();',
            '  (void)nor_read_backlight_setting(); /* preserved on SPI, not used */\n'
            '  surf_backlight_time = 12u; /* 12 x 5 s = 60 s; 0 = always */')
    replace(main, '  for (;;) {\n    uint32_t cen = surf_run(start);',
            '#if !FLUX_WITH_SURF\n  for (;;) {\n    uint32_t cen = surf_run(flux_uv21_home(start));\n#else\n  start = flux_uv21_home(start); /* Flux is the authoritative RX VFO */\n  for (;;) {\n    uint32_t cen = surf_run(start);\n#endif')
    # Board-owned AF/squelch path reuses upstream's shared BK receiver
    # register routine; never duplicate chip transactions in Flux UI code.
    bk = base / "bk.c"
    replace(bk, 'void bk_tune(uint32_t hz, int wide) {',
            '''static uint16_t uv21_mon_sq[4];
static uint8_t uv21_mon_on;
int uv21_rx_monitor_enabled(void) { return uv21_mon_on; }
void uv21_rx_monitor_set(int on) {
  on = !!on;
  if (!on) {
    gpio_set(SPEAKER_AMP, 0);
    bk_write_reg(0x47, AF_MUTE);
    if (uv21_mon_on) bk_rx_squelch(0, 0, 0, uv21_mon_sq);
    uv21_mon_on = 0;
    return;
  }
  if (uv21_mon_on) return;
  bk_rx_squelch(0, 0, 1, uv21_mon_sq);
  bk_write_reg(0x47, AF_FM);
  gpio_set(SPEAKER_AMP, 1);
  uv21_mon_on = 1;
}

void bk_tune(uint32_t hz, int wide) {''')
    umod = base / "umod.c"
    replace(umod, '#include "base.h"',
            '#include "base.h"\n#include "flux_module_ui2.h"\n#include "flux_module_fsk3.h"')
    replace(umod, 'static void run_image(const um_api_t *api, uint32_t off, uint32_t len, uint32_t entry) {',
            'static void run_image(const um_api_t *api, uint32_t off, uint32_t len, uint32_t entry) {\n'
            '  flux_uv21_mod_ui_reset();\n'
            '  flux_uv21_mod_fsk3_set_hz(api->rx_hz());')
    replace(umod, '  int r = f(api, arena + ram_at, ARENA_BYTES - ram_at);',
            '  int r = f(api, arena + ram_at, ARENA_BYTES - ram_at);\n'
            '  flux_uv21_mod_fsk3_cleanup(api->rx_hz());')
    # ISR and foreground poll share one bounded hardware drain. Preserve
    # PRIMASK across foreground polling; error bytes cannot complete reset.
    con=base/"con.c"
    replace(con, 'static volatile uint32_t rx_head, rx_tail;',
            'static volatile uint32_t rx_head, rx_tail;\n'
            'static volatile uint32_t rx_good, rx_error, rx_drop, rx_poll;')
    old=con.read_text()
    a=old.index('void USART1(void) {')
    b=old.index('  uint32_t t = rx_tail;',a)
    old=old[:a]+"""/* AT32 USART status bits 0..3: parity, framing, noise, overrun.
 * Read STS then DT even on errors to release the hardware receiver. */
static void rx_drain(int polled) {
  for(unsigned budget=0;budget<32;budget++){
    uint32_t st=U_STS;
    if(!(st & (STS_RDBF | 15u)))break;
    uint8_t b=(uint8_t)U_DT;
    if(st&15u){rx_error++;kdh_at=0;continue;}
    rx_good++;
    if(polled)rx_poll++;
    kdh_feed(b);
    uint32_t h=rx_head;
    if(h-rx_tail<RX_N){rx_buf[h&(RX_N-1)]=b;rx_head=h+1;}
    else rx_drop++;
  }
}
void USART1(void){rx_drain(0);}

void flux_uart_health(void){
  con_kv_dec("uart_rx",rx_good);
  con_kv_dec("uart_err",rx_error);
  con_kv_dec("uart_drop",rx_drop);
  con_kv_dec("uart_poll",rx_poll);
}

int con_getc(void) {
  if(U_STS&(STS_RDBF|15u)){
    uint32_t mask;
    __asm volatile("mrs %0, primask\\n cpsid i":"=r"(mask)::"memory");
    rx_drain(1);
    __asm volatile("msr primask, %0"::"r"(mask):"memory");
  }
"""+old[b:]
    con.write_text(old)
    replace(base/"base.h",'int con_getc(void);','void flux_uart_health(void);\nint con_getc(void);')
    # Write-only LCD: stream the real full foreground redraw, not a
    # framebuffer or a second renderer. No capture traffic when inactive.
    panel=base/"panel.c"
    replace(panel, 'void panel_window(int x, int y, int w, int h) {',
            """static uint8_t capture, cap_n;
static uint16_t cap_crc;
static __attribute__((noinline)) void cap_update(unsigned v) {
  v &= 255u;
  cap_crc ^= (uint16_t)(v<<8);
  for(unsigned i=0;i<8;i++)
    cap_crc=(uint16_t)((cap_crc<<1)^((cap_crc&0x8000u)?0x1021u:0u));
}
static void cap_byte(unsigned v) {cap_update(v);con_hex(v,2);}
static void cap_flush(void) {
  if(cap_n){con_nl();cap_n=0;surf_check_power_off();}
}
static void cap_rect(unsigned op,int x,int y,int w,int h) {
  cap_flush();con_puts("ui ");con_putc((char)op);con_putc(' ');
  cap_update(op);
  cap_byte(x);cap_byte(y);cap_byte(w);cap_byte(h);
}
void ui_capture_begin(void) {
  cap_crc=0;cap_n=0;capture=1;
  con_puts("ui begin 128 160");con_nl();
}
void ui_capture_end(void) {
  cap_flush();capture=0;con_puts("ui end ");con_hex(cap_crc,4);con_nl();
}
static void panel_window_raw(int x, int y, int w, int h) {""")
    replace(panel, 'void panel_put(const uint16_t *px, int n) {',
            """void panel_window(int x,int y,int w,int h) {
  if(capture){cap_rect('w',x,y,w,h);con_nl();}
  panel_window_raw(x,y,w,h);
}
void panel_put(const uint16_t *px, int n) {
  if(capture)for(int i=0;i<n;i++){
    if(!cap_n)con_puts("ui p ");
    cap_byte(px[i]>>8);cap_byte(px[i]);
    if(++cap_n==32)cap_flush();
  }""")
    replace(panel, 'void panel_end(void) {', 'void panel_end(void) {\n  if(capture)cap_flush();')
    replace(panel, '  panel_window(x, y, w, h);',
            """  if(capture){cap_rect('f',x,y,w,h);cap_byte(c>>8);cap_byte(c);con_nl();}
  panel_window_raw(x, y, w, h);""")
    replace(base/"base.h",'void panel_end(void);',
            'void panel_end(void);\nvoid ui_capture_begin(void);\nvoid ui_capture_end(void);')
    keys=base/"keys.c"
    replace(keys,'static void cols_idle(void) {',
            """int keys_held_key(void) {
  return k.stable == NONE ? -1 : (int)k.stable;
}
/* The physical keypad has priority. Queue complete gestures atomically. */
int keys_remote_tap(unsigned key,unsigned hold) {
  if(key>K_AB||k.len||k.stable!=NONE||k.raw_prev!=NONE)return 0;
  if(hold && key!=K_0)return 0;
  push(key,KEV_PRESS);push(key,hold?KEV_LONG:KEV_SINGLE);push(key,KEV_RELEASE);
  return 1;
}
static void cols_idle(void) {""")
    replace(base/"base.h",'int keys_pop(key_event_t *e);',
            'int keys_pop(key_event_t *e);\nint keys_held_key(void);\nint keys_remote_tap(unsigned key,unsigned hold);')
    # One existing UART parser; never accept virtual input during upload.
    replace(umod,'  const uint8_t *tok[5] = {0};',
            """  if(n>=2&&line[0]=='u'&&line[1]=='i'){
    if(n==4&&line[2]==' '&&line[3]=='?'){
      con_puts("ui caps");con_kv_dec("foreground",flux_ui_foreground);
      con_puts(" keys=1 snap=2");con_nl();
    }else if(!in_surf){con_puts("ui bad busy");con_nl();}
    else if(n==7&&!__builtin_memcmp(line,"ui snap",7)){
      flux_ui_snapshot=1;
    }else if(n==9&&!__builtin_memcmp(line,"ui key ",7)){
      unsigned key;
      if(num(line+7,2,&key)&&keys_remote_tap(key,0))con_puts("ui ok key");
      else con_puts("ui bad key");
      con_nl();
    }else if(n==10&&!__builtin_memcmp(line,"ui key 00l",10)){
      con_puts(keys_remote_tap(K_0,1)?"ui ok key":"ui bad key");con_nl();
    }else{con_puts("ui bad unsupported");con_nl();}
    return CONT;
  }
  const uint8_t *tok[5] = {0};""")
    replace(umod,'#include "flux_module_ui2.h"',
            '#include "flux_module_ui2.h"\n#include "flux_panel.h"')
    # The existing, bounded serial line parser owns all palette commands
    # in either home or SURF mode. No new ISR, no extra UART consumer, and
    # no changes to the signed U2M command/loader flow.
    replace(umod, '#include "flux_module_ui2.h"',
            '#include "flux_module_ui2.h"\n'
            '#include "hw.h"\n'
            '#include "../../../c/common/flux_theme.h"\n'
            '#include "flux_theme_uart.h"\n'
            '#include "flux_rx_probe_uart.h"\n'
            '#include "flux_storage_uart.h"')
    replace(umod,
            '  const uint8_t *tok[5] = {0};',
            '  if (flux_uv21_theme_handle(line,n)) return CONT;\n'
            '  if (flux_uv21_rx_probe_handle(line,n,in_surf)) return CONT;\n'
            '  if (flux_uv21_storage_handle(line,n,in_surf)) return CONT;\n'
            '  const uint8_t *tok[5] = {0};')
    # Library operations leave foreground first, then own the full arena.
    replace(umod, 'int umod_pending(void) { return pending_want != 0; }',
            'static unsigned pending_fs;\nint umod_pending(void) { return pending_want != 0 || pending_fs != 0; }')
    replace(umod, '  if (flux_uv21_storage_handle(line,n,in_surf)) return CONT;',
            '  int fs=fs_library_request(line,n,in_surf);\n'
            '  if(fs>=0)return fs;\n'
            '  if (flux_uv21_storage_handle(line,n,in_surf)) return CONT;')
    replace(umod, '/* one line: CONT, LEAVE',
            'static void run_image(const um_api_t *api,uint32_t off,uint32_t len,uint32_t entry);\n'
            '#include "flux_store_library.h"\n'
            '/* one line: CONT, LEAVE')
    replace(umod, '  uint32_t want = pending_want;\n  pending_want = 0;',
            '  if(pending_fs){fs_library_session(api);return;}\n'
            '  uint32_t want = pending_want;\n  pending_want = 0;')
    s = umod.read_text()
    a = s.index('  } else if (len[1] == 1 && cmd[0] == \'s\') {')
    b = s.index('  } else if (len[1] == 1 && cmd[0] == \'r\') {', a)
    umod.write_text(s[:a] + '  } else if (len[1] == 1 && cmd[0] == \'s\') {\n    bad("sotto-disabled", 0);\n' + s[b:])
    replace(umod, '  uint32_t v, w;', '  uint32_t v;')
    # Upload input is dead before execution. The image length gate reserves
    # RAM_MIN bytes at the arena tail, even for a maximum-sized image.
    # This avoids a 160-byte stack allocation while the foreground is live.
    replace(umod, '  uint8_t line[UM_LINE_MAX];',
            '  _Static_assert(UM_LINE_MAX <= RAM_MIN, "upload line fits reserved tail");\n'
            '  uint8_t *line = arena + ARENA_BYTES - UM_LINE_MAX;')

    bk = root / "c/common/bk4829.c"
    replace(bk, '#include "bk4829.h"\n',
            '#include "bk4829.h"\n'
            '#if defined(UV21_TX_BAND_LOCK) && (UV21_TX_BAND_LOCK != 8)\n'
            'extern int flux_uv21_txdog_armed(void);\n'
            '#endif\n')
    replace(bk, 'uint16_t bk_rx_only(uint32_t reg, uint32_t v) {\n'
                '  reg &= 0x7Fu;\n'
                '  v &= 0xFFFFu;\n'
                '  if (reg == REG_30 && (v & 0x00F0u)) return (uint16_t)(v & ~0x000Eu);\n',
            'uint16_t bk_rx_only(uint32_t reg, uint32_t v) {\n'
            '  reg &= 0x7Fu;\n'
            '  v &= 0xFFFFu;\n'
            '#if defined(UV21_TX_BAND_LOCK) && (UV21_TX_BAND_LOCK != 8)\n'
            '  if (flux_uv21_txdog_armed()) return (uint16_t)v;\n'
            '#endif\n'
            '  if (reg == REG_30 && (v & 0x00F0u)) return (uint16_t)(v & ~0x000Eu);\n')

    nor = base / "nor.c"
    replace(nor, 'void nor_read(uint32_t addr, uint8_t *buf, uint32_t n) {',
            'static void nor_wren(void) {\n'
            '  gpio_set(NOR_CS, 0);\n'
            '  (void)xfer(0x06u);\n'
            '  gpio_set(NOR_CS, 1);\n'
            '}\n'
            'static int nor_wait_wip(void) {\n'
            '  for (uint32_t i = 0; i < 2000000u; i++) {\n'
            '    gpio_set(NOR_CS, 0);\n'
            '    (void)xfer(0x05u);\n'
            '    uint32_t st = xfer(0x00u);\n'
            '    gpio_set(NOR_CS, 1);\n'
            '    if (!(st & 1u)) return 0;\n'
            '    if ((i & 0x3FFu) == 0u) surf_check_power_off();\n'
            '  }\n'
            '  return -1;\n'
            '}\n'
            'int nor_erase_4k(uint32_t addr) {\n'
            '  if (addr < 0x160000u || addr >= 0x1E0000u || (addr & 0xFFFu)) return -1;\n'
            '  nor_wren();\n'
            '  gpio_set(NOR_CS, 0);\n'
            '  (void)xfer(0x20u);\n'
            '  (void)xfer((addr >> 16) & 0xFFu);\n'
            '  (void)xfer((addr >> 8) & 0xFFu);\n'
            '  (void)xfer(addr & 0xFFu);\n'
            '  gpio_set(NOR_CS, 1);\n'
            '  return nor_wait_wip();\n'
            '}\n'
            'int nor_prog_page(uint32_t addr, const uint8_t *buf, uint32_t n) {\n'
            '  if (addr < 0x160000u || addr >= 0x1E0000u || n == 0u || n > 256u) return -1;\n'
            '  if (addr + n > 0x1E0000u || ((addr & 0xFFu) + n) > 256u) return -1;\n'
            '  nor_wren();\n'
            '  gpio_set(NOR_CS, 0);\n'
            '  (void)xfer(0x02u);\n'
            '  (void)xfer((addr >> 16) & 0xFFu);\n'
            '  (void)xfer((addr >> 8) & 0xFFu);\n'
            '  (void)xfer(addr & 0xFFu);\n'
            '  for (uint32_t i = 0; i < n; i++) (void)xfer(buf[i]);\n'
            '  gpio_set(NOR_CS, 1);\n'
            '  return nor_wait_wip();\n'
            '}\n'
            'void nor_read(uint32_t addr, uint8_t *buf, uint32_t n) {')

    (base / "sotto.c").unlink()
    mf = root / "radios/uv21/Makefile"
    s = mf.read_text()
    s = s.replace('\tbuild/base/uv21_surf.o', '$(if $(filter 1,$(FLUX_WITH_SURF)),\tbuild/base/uv21_surf.o)')
    a = s.index('SOTTO_LIB :=')
    b = s.index('# (base.bin', a)
    s = s[:a] + '''FLUX_WITH_SURF ?= 1
FLUX_WITH_EXPLORE ?= 1
UV21_TX_BAND_LOCK ?= 1
ifdef FLUX_UV21_CONFIG_FSK
CFLAGS += -DFLUX_UV21_CONFIG_FSK=$(FLUX_UV21_CONFIG_FSK)
endif
CFLAGS += -DFLUX_WITH_SURF=$(FLUX_WITH_SURF) -DFLUX_WITH_EXPLORE=$(FLUX_WITH_EXPLORE) -DUV21_TX_BAND_LOCK=$(UV21_TX_BAND_LOCK) -DFLUX_BIND_RX_ONLY -DFLUX_ENABLE_RGB565_THEMES -DMC_STORED_MODULES -DKU_BASE=0x160000u -ffunction-sections -fdata-sections -flto=full
# Keep EABI libcalls and 64-bit crypto shifts in stable non-LTO objects.
build/base/k6_mem.o build/base/common_mod_core.o: CFLAGS += -fno-lto
ifeq ($(FLUX_WITH_SURF),0)
build/base/surf.o: CFLAGS += -Wno-unused-function -Wno-unused-variable
endif
LEAN_OBJ := build/base/common_flux_rx_squelch.o build/base/common_flux_settings.o build/base/common_flux_vfo.o build/base/common_flux_rx_memories.o build/base/common_flux_station_snapshot.o $(if $(filter 1,$(FLUX_WITH_EXPLORE)),build/base/common_flux_explore.o build/base/common_flux_explore_observe.o) build/base/common_flux_theme.o build/base/common_flux_widgets.o build/base/common_flux_dashboard_bindings.o build/base/common_flux_display.o build/base/common_mod_core.o build/base/k6_mem.o build/base/k6_uldiv.o build/base/user_store.o
build/base/user_store.o: ../../c/k6/user_store.c | build/base
	$(CC) $(CFLAGS) -ffunction-sections -fdata-sections -c -o $@ $<
build/base/k6_%.o: ../../c/k6/k6_%.c | build/base
	$(CC) $(CFLAGS) -ffunction-sections -fdata-sections -c -o $@ $<
build/base.elf: $(BASE_OBJ) base/base.ld $(LEAN_OBJ)
	$(LD) -T base/base.ld --gc-sections -o $@ $(BASE_OBJ) $(LEAN_OBJ)

''' + s[b:]
    mf.write_text(s)

    # The legacy UV-21 SURF drew frequency vertically. Keep the real,
    # shared SURF state machine, radio reads and input behavior unchanged;
    # change only its RGB565 presentation to a familiar horizontal scan.
    # The pinned upstream checkout is never modified.
    screen = root / "radios/uv21/surf/uv21_surf.c"
    source = screen.read_text()
    marker = "#define SF_API uv_api_t\n"
    if source.count(marker) != 1:
        raise ValueError("unexpected UV-21 SURF API marker")
    source = source.replace(marker, marker + "#define SURF_OWN_ROWS 1\n", 1)
    begin = source.index("static void axis(sf_t *s) {")
    end = source.index("\n#ifdef SURF_OWN_ROWS\nstatic void rows_draw", begin)
    source = source[:begin] + '#include "uv21_horizontal.inc"\n' + source[end:]
    # Native SURF is part of the same Flux theme system as standby.
    # The core's quantized history remains palette-independent.
    source = source.replace('#include "uv21_surf.h"',
        '#include "uv21_surf.h"\n#include "../../../c/common/flux_theme.h"\n#include "../base/base.h"\n#include "../base/flux_panel.h"')
    import re
    roles = {"BG":"BG","TBG":"SELECTED_BG","FG":"TEXT","DIM":"MUTED",
             "HAIR":"MUTED","BAR":"RX","MID":"ACCENT","LIVE":"RX",
             "RED":"WARNING","ALERT":"WARNING","CYAN":"ACCENT","DIV":"MUTED"}
    for name, role in roles.items():
        source, n = re.subn(r"(?m)^#define " + name + r" RGB\([^\n]+\)$",
                            "#define " + name + " flux_theme_color(FLUX_UI_" + role + ")", source)
        if n != 1:
            raise ValueError("SURF color anchor: " + name)
    start = source.index("static const uint16_t HEAT[16] = {")
    end = source.index("};", start) + 2
    source = source[:start] + """/* 15 is unknown, not the loudest signal. */
static uint16_t surf_heat(unsigned q) {
  return q >= 15u ? BG : flux_theme_waterfall((uint8_t)(q * 255u / 14u));
}
static uint32_t surf_theme_seen;
""" + source[end:]
    # Only this horizontal presentation is compiled in the lean overlay.
    source = source.replace('#define FREQ_Y 11', '#define FREQ_Y 10')
    source = source.replace('#define FREQ_H 11', '#define FREQ_H 21')
    source = source.replace('#define FREQ_FONT 1', '#define FREQ_FONT 2')
    source = source.replace('#define BY 24', '#define BY 42')
    source = source.replace('#define DBX 60', '#define DBX 2')
    source = source.replace('  s->t_flush = s->now;',
        '  s->t_flush = s->now;\n'
        '  if (surf_theme_seen != flux_theme_generation()) {\n'
        '    surf_theme_seen = flux_theme_generation();\n'
        '    api->fill(0, 0, SCR_W, SCR_H, BG); s->sdirty = 1;\n'
        '  }')
    source = source.replace('TITLE_H, FG, TBG, 0);',
                            'TITLE_H, flux_theme_color(FLUX_UI_SELECTED_TEXT), TBG, 0);')
    source = source.replace('DBX - 2, FREQ_H, FG, BG, FREQ_FONT);',
                            'SCR_W, FREQ_H, FG, BG, FREQ_FONT);')
    source = source.replace('t, DBX, FREQ_Y, SCR_W - DBX + 2, FREQ_H,',
                            't, DBX, 31, SCR_W, 10,')
    # Capture only a complete render; the frequency editor intentionally
    # preserves the old chart and cannot reconstruct its previous pixels.
    source = source.replace('  s->t_flush = s->now;',
        '  int shot=flux_ui_snapshot;\n'
        '  if(shot && s->ed==3){con_puts("ui bad editing");con_nl();flux_ui_snapshot=0;shot=0;}\n'
        '  if(shot){ui_capture_begin();api->fill(0,0,SCR_W,SCR_H,BG);s->sdirty=1;}\n'
        '  s->t_flush = s->now;')
    source = source.replace('  s->sdirty = 0;\n}\n\nuint32_t uv21_surf_state_size',
        '  s->sdirty = 0;\n'
        '  if(shot){ui_capture_end();flux_ui_snapshot=0;}\n}\n\nuint32_t uv21_surf_state_size')
    source = source.replace('if (s->now - s->t_flush >= FLUSH_MS',
                            'if (flux_ui_snapshot || s->now - s->t_flush >= FLUSH_MS')
    # Force a complete repaint on live theme changes, including HOLD.
    screen.write_text(source)
    from shutil import copyfile
    for name in ("flux_module_ui2.h", "flux_module_ui2.c", "flux_module_fsk3.h", "flux_module_fsk3.c"):
        copyfile(Path(__file__).with_name(name), base / name)
    copyfile(Path(__file__).with_name("flux_theme_uart.h"),
             base / "flux_theme_uart.h")
    copyfile(Path(__file__).with_name("flux_rx_probe_uart.h"),
             base / "flux_rx_probe_uart.h")
    for name in ("flux_storage_uart.h","flux_uv21_storage_layout.h","flux_store_library.h"):
        copyfile(Path(__file__).with_name(name),base/name)
    copyfile(Path(__file__).with_name("uv21_horizontal.inc"),
             screen.with_name("uv21_horizontal.inc"))
