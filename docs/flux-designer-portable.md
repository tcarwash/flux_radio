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
