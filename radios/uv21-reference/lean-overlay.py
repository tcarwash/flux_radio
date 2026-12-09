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
    replace(surf, '#include "hw.h"', '#include "hw.h"\n#include "rf_rx.h"\n#include "flux_panel.h"\n#include "flux_module_ui2.h"\nstatic uint8_t status_requested;')
    # U2M level 2 appends four screen/key callbacks only; keep every
    # old API-1 byte offset and the ABI/signing format unchanged.
    mod_api = root / "radios/uv21/mod/uv21_mod.h"
    replace(mod_api, '#define UM_LEVEL 1', '#define UM_LEVEL 2')
    replace(mod_api, '  int (*front_end)(int step);                   /* the receive band switch\'s mode (0 asks) */',
            '  int (*front_end)(int step);                   /* the receive band switch\'s mode (0 asks) */\n'
            '  void (*lcd_text)(unsigned line,const char *value); /* API 2 */\n'
            '  void (*lcd_bar)(unsigned line,uint32_t done,uint32_t total);\n'
            '  int (*lcd_flush)(void);\n'
            '  int (*key_poll)(void);')
    replace(surf, '                                tune, rx_hz, ms, front_end};',
            '                                tune, rx_hz, ms, front_end,\n'
            '                                flux_uv21_mod_ui_text,flux_uv21_mod_ui_bar,\n'
            '                                flux_uv21_mod_ui_flush,flux_uv21_mod_key_poll};')
    replace(surf,
            '  uint32_t v = (raw >> 4) & 0xFFu;',
            '  /* Flux owns the factory threshold interpretation. */')
    replace(surf,
            '  return v > t[5] ? 4 : v > t[4] ? 3 : v > t[3] ? 2 : v > t[2] ? 1 : 0;',
            '  return flux_rx_battery_bars(raw, t, 6);')
    replace(surf, 'static void tune(uint32_t hz, int wide) { bk_tune(hz, wide); }',
            'static void tune(uint32_t hz, int wide) { flux_rf_tune_rx(0,hz,wide ? FLUX_RF_WIDE : FLUX_RF_NARROW); }')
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
            '  if (umod_pending()) {\n'
            '    home_hz = start_hz;\n'
            '    umod_run_session(&um_api, surf_check_power_off);\n'
            '    return start_hz;\n'
            '  }\n'
            '  uv_api_t api =')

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
    replace(main, '#include "hw.h"', '#include "hw.h"\n#include "flux_panel.h"')
    replace(main, '  surf_backlight_time = nor_read_backlight_setting();',
            '  (void)nor_read_backlight_setting(); /* preserved on SPI, not used */\n'
            '  surf_backlight_time = 12u; /* 12 x 5 s = 60 s; 0 = always */')
    replace(main, '  for (;;) {\n    uint32_t cen = surf_run(start);',
            '  start = flux_uv21_home(start); /* Flux is the authoritative RX VFO */\n'
            '  for (;;) {\n    uint32_t cen = surf_run(start);')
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
            '#include "base.h"\n#include "flux_module_ui2.h"')
    replace(umod, 'static void run_image(const um_api_t *api, uint32_t off, uint32_t len, uint32_t entry) {',
            'static void run_image(const um_api_t *api, uint32_t off, uint32_t len, uint32_t entry) {\n'
            '  flux_uv21_mod_ui_reset();')
    # The existing, bounded serial line parser owns all palette commands
    # in either home or SURF mode. No new ISR, no extra UART consumer, and
    # no changes to the signed U2M command/loader flow.
    replace(umod, '#include "flux_module_ui2.h"',
            '#include "flux_module_ui2.h"\n'
            '#include "hw.h"\n'
            '#include "../../../c/common/flux_theme.h"\n'
            '#include "flux_theme_uart.h"\n'
            '#include "flux_rx_probe_uart.h"')
    replace(umod,
            '  const uint8_t *tok[5] = {0};',
            '  if (flux_uv21_theme_handle(line,n)) return CONT;\n'
            '  if (flux_uv21_rx_probe_handle(line,n,in_surf)) return CONT;\n'
            '  const uint8_t *tok[5] = {0};')
    s = umod.read_text()
    a = s.index('  } else if (len[1] == 1 && cmd[0] == \'s\') {')
    b = s.index('  } else if (len[1] == 1 && cmd[0] == \'r\') {', a)
    umod.write_text(s[:a] + '  } else if (len[1] == 1 && cmd[0] == \'s\') {\n    bad("sotto-disabled", 0);\n' + s[b:])
    replace(umod, '  uint32_t v, w;', '  uint32_t v;')
    (base / "sotto.c").unlink()
    mf = root / "radios/uv21/Makefile"
    s = mf.read_text()
    a = s.index('SOTTO_LIB :=')
    b = s.index('# (base.bin', a)
    s = s[:a] + '''CFLAGS += -DFLUX_ENABLE_RGB565_THEMES\nLEAN_OBJ := build/base/common_flux_rx_squelch.o build/base/common_flux_vfo.o build/base/common_flux_theme.o build/base/common_flux_widgets.o build/base/common_flux_display.o build/base/common_mod_core.o build/base/k6_mem.o build/base/k6_uldiv.o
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
    screen.write_text(source)
    from shutil import copyfile
    for name in ("flux_module_ui2.h", "flux_module_ui2.c"):
        copyfile(Path(__file__).with_name(name), base / name)
    copyfile(Path(__file__).with_name("flux_theme_uart.h"),
             base / "flux_theme_uart.h")
    copyfile(Path(__file__).with_name("flux_rx_probe_uart.h"),
             base / "flux_rx_probe_uart.h")
    copyfile(Path(__file__).with_name("uv21_horizontal.inc"),
             screen.with_name("uv21_horizontal.inc"))
