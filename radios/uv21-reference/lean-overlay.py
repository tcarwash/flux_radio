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
    replace(surf, '#include "hw.h"', '#include "hw.h"\n#include "rf_rx.h"\n#include "flux_panel.h"\nstatic uint8_t status_requested;')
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
    replace(surf, '  if (umod_pending()) {', '  if (umod_pending()) {\n    status_requested=0;')
    s = surf.read_text()
    a = s.index('  if (umod_take_sotto(')
    b = s.index('  wake_hz = api.wake_hz;', a)
    surf.write_text(s[:a] + '''  if (status_requested) {
    status_requested=0;
    flux_uv21_home(cen ? cen : start_hz);
  }
''' + s[b:])
    umod = base / "umod.c"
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
    s = s[:a] + '''LEAN_OBJ := build/base/common_flux_widgets.o build/base/common_flux_display.o build/base/common_mod_core.o build/base/k6_mem.o build/base/k6_uldiv.o
build/base/k6_%.o: ../../c/k6/k6_%.c | build/base
	$(CC) $(CFLAGS) -ffunction-sections -fdata-sections -c -o $@ $<
build/base.elf: $(BASE_OBJ) base/base.ld $(LEAN_OBJ)
	$(LD) -T base/base.ld --gc-sections -o $@ $(BASE_OBJ) $(LEAN_OBJ)

''' + s[b:]
    mf.write_text(s)
