# Flux Designer: cross-device source, native K6 packaging

**2026-12-09 integration checkpoint.** The web editor at `/themes` used
to assume K6's 128×64 monochrome screen everywhere. The original K6 editor,
bitmap layers, fixed widget coordinates, theme token, native `.fluxtheme`
packaging and existing named theme library all remain unchanged.

## What changed

The target selector now loads *real target descriptors* from
`radios/profiles/devices.json`, for FD6818B K6, FD6818 original K6, and
the observed 128×160 RGB565 UV-21 V0.06 panel. The original K6 editor
canvas remains fully editable at exactly 128×64, including pixel glyphs,
the hierarchical widget editor, preview radio state, graphics, undo/redo,
and saved themes.

A separate **responsive target preview** is shown below the editor.
For K6 it shows the native monochrome source geometry; for UV-21 it
reflows the same semantic status, VFO A/B, signal and footer widgets
to the 128×160 portrait screen. The frequency axis of the synthetic
SURF preview runs **left-to-right**, with signal bars growing upward and
waterfall history below. There is no 90-degree rotation, full-screen
pixel stretching, live RF data or pretend firmware UI compatibility.
The preview is browser-rendered, not a screenshot from physical UV-21
hardware. This is deliberately labeled in the UI.

The shared semantic palette roles are: `background`, `foreground`,
`accent`, `muted`, `signal`, `waterfall`, and `warning`. Editors
can change them in the visible target preview; values are persistent
in local browser storage without changing an existing K6 mono theme.
A visual layout edit updates the preview immediately. Native K6 theme
export is still a separate button labeled `Export .fluxtheme (K6 native)`.

## Portable source design format (NOT radio-installable)

`Export cross-platform .fluxdesign.json` produces a versioned JSON
source document with `kind=flux-responsive-theme-design`, `schema=1`,
semantic RGB palette, source K6 theme token, responsive layout-policy
version, and explicit preview-target IDs. All output includes
`native_installable=false`, `signed=false` and
`physical_tested=false`. The backend uses the existing K6 theme token
validator; the palette must have exactly seven validated 6-digit RGB
colors. Unknown schemas, corrupted source tokens, unexpected target
lists, or fake safety flags are refused. The matching Import design
control round-trips without silently normalizing or rewriting the
original K6 theme token. These are design-source files and are never
`K6T`, `K6M`, `U2M` or firmware images.

The independent native K6 `/themes/export` and `/themes/import`
routes still pack/unpack actual `K6T` .fluxtheme files and remain
unchanged; a portable design JSON is *not* installable on UV-21.
Any future conversion must add a target-specific display service,
theme reader/storage, signing/capability binding, layout bounds checks,
and physical font/screen performance validation. K6 mono graphics and
exact byte-for-byte runtime layouts cannot simply be applied to
RGB565 color panels.

## Validation

- Python/Flask tests validate device profiles, strict source schema,
  round-trip, reject forged native-install flags, and native K6T export.
- A real headless Chrome/Playwright test drives the live editor, switches
  all three target profiles, verifies 128×64/128×160 viewBox dimensions,
  sees the UV-21 VFO widgets, tests horizontal SURF layout, changes the
  palette without modifying K6T, exports and imports a JSON design,
  and refuses silent K6 token mutation.
- The existing K6 Designer package, theme library, profile builder,
  emulator and theme-tool regressions must still pass.
- Browser compatibility does not establish firmware readiness on the
  physical radio. No radio flashed, no modules installed.

**Next:** connect the semantic palette and responsive widget layout to
an actual UV-21 Designer runtime adapter, with a bounded native API for
display and key events. Integrate module-view rendering without changing
signed loader ABIs; data-only designs must remain explicitly non-installable
until that adapter passes emulator, RAM/stack and physical gates.

## Module view portability boundary

`c/common/flux_module_view.h` now provides optional, **source-level**
module view operations. K6 level-6+ uses its existing native monochrome
LCD text/bar/flush service. UV-21 U2M still exposes only serial `say()`
for a module; its responsive browser theme preview does not create
hardware module-screen callbacks or a radio-installable theme. The
portable RX Survey uses the same title/progress code on K6 and emits the
same data as serial on UV-21. The native UV-21 screen service is a later
ABI/capability-gated development milestone.


## UV-21 live Designer palette adapter (2026-12-09)

The **color palette subset** of the portable design now has a real UV-21
runtime path. This is *not* the full K6 layout/bitmap or module-theme
installer. The shared `c/common/flux_theme.c` now accepts seven RGB565
Designer color roles, maps them to the existing nine hardware-rendering
roles, and generates a 16-entry RGB565 waterfall gradient in a fixed
static buffer. The existing four factory palettes, K6 monochrome
behavior, and existing `flux_display_color()`/`flux_waterfall_color()`
call sites remain unchanged. No dynamic allocation or framebuffer.

The existing 115200-baud serial line dispatcher in the pinned UV-21
base now recognizes a separately namespaced, checksum-protected
`th` command. The command format is:

```text
th ?
th set <28 hex RGB565 nibbles> <CRC16-XMODEM, 4 hex nibbles>
th reset
```

The wire order is **background, foreground, accent, muted, signal,
waterfall, warning**. Each color is big-endian RGB565; CRC16/XMODEM runs
over the resulting fourteen binary bytes. Invalid length, invalid
hexadecimal, bad checksum, or palette collision is rejected before any
color changes. An accepted command updates **RAM only**, not the
factory NOR record or calibration, and is lost on reset/reboot. The
foreground home/status screen redraws on the next loop after a palette
generation change, never in a USART ISR. The U2M signed-module parser,
module ABI, and RF/PA/speaker protections are unchanged. The native
upstream SURF screen still uses some non-theme hardcoded colors; it
is **not yet fully Designer-colored**.

Use the editor's **Copy UV-21 live preview command** button to produce
a validated command without touching any radio. Or export a
`.fluxdesign.json` source and print a command offline:

```bash
python3 tools/flux_theme_uart.py my-theme.fluxdesign.json
```

To apply to a UV-21 already running firmware with the `th` service,
install `pyserial`, connect its K-plug cable, identify the correct
serial port, and explicitly choose to send a **volatile** preview:

```bash
python3 tools/flux_theme_uart.py my-theme.fluxdesign.json \
  --apply --port /dev/serial/by-id/verified-uv21-cable
python3 tools/flux_theme_uart.py --status \
  --apply --port /dev/serial/by-id/verified-uv21-cable
python3 tools/flux_theme_uart.py --reset \
  --apply --port /dev/serial/by-id/verified-uv21-cable
```

These actions use only normal text lines to the existing serial console;
they do not invoke the bootloader, upload a module, key the radio, or
write flash. **Do not treat the cable script as proof of theme persistence
or hardware acceptance.** A previous firmware build will not understand
`th` and the CLI will time out without changing it.

Native/host validation:
- `tests/test_flux_theme.py` checks every RGB565 role, waterfall
  endpoints, fallback built-in themes, rejection, and unchanged mono.
- `tests/test_flux_theme_uart.py` covers wire length, RGB565 channel
  quantization, CRC16/XMODEM, source-file validation and safe CLI dry-run.
- `tests/test_flux_uv21_reference.py` executes the *linked Cortex-M4
  firmware* in the UV-21 emulator: bad/short serial commands leave
  physical-framebuffer output unchanged; a good command changes actual
  LCD pixels without a key press; reset and built-in theme selector
  restore factory colors; module UART and RF guards still operate.
- The live command button is also exercised in the Chrome Designer
  browser regression and the read-only Flask endpoint test.

Resource gate, for this new adapter: **37,072 B flash**, leaving
**24,368 B** of the 60-KiB application budget, and **14,064 B static
RAM**, leaving **2,320 B** before runtime stack and interrupt use.
Relative to the earlier 35,680-B / 13,880-B checkpoint, that is
+1,392 B flash and +184 B static RAM. The previous 36.5-KiB
development-size alarm is adjusted to a **37.5-KiB bound** for this
measured feature, not the actual flash limit. Retain the minimum
2-KiB RAM reserve; do not grow a framebuffer or persist themes without
stack/timing evidence. This image has **not been physically flashed or
verified**.
