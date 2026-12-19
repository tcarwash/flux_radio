# Catalog screenshots from the K6 simulator

**Status:** generated 2026-11-28, using the compiled FD6818B Flux firmware in
`sim.k6ide.K6Workbench`/`sim.k6emu`. All 36 locally bundled Catalog modules
were installed into **temporary, isolated emulator SPI images**, in two groups
of 18. The firmware's own on-radio Catalog UI was opened with virtual MENU
and DOWN keys. A unique 128 × 64 hardware-display-model frame was captured
with each module highlighted and exported at 5× nearest-neighbor scale.

**Important:** these are screenshots of the **on-radio Catalog selection**,
not screenshots of each module *executing*. There is no fabricated on-module
LCD content, no RF transmission, no real-radio test, and no claim that a
blocked or WIP module can run on current firmware. A separate attempt to run
one Morse bundle in the full emulator returned module-load error `-3`; the
corresponding selection screenshot remains valid. Some modules never draw a
unique LCD view and are inherently headless. Runtime examples can be added
later only after their emulated launches are validated.

The 36 images live in
`tools/k6_store_templates/static/module-shots/<slug>-sim.png`. The
[manifest](../tools/k6_store_templates/static/module-shots/manifest.json)
records each local bundle's stable ID, name, API level, status, SHA-256 of the
original module binary, batch, selected row number and raw display-pixel hash,
plus the compiled firmware image SHA-256. No signing key, SPI backup or
personal capture is included. Catalog previews are attached **only** when the
cached local module's current binary hash and stable ID match the recorded
capture. After rebuilding/replacing a module, a stale screenshot disappears
until recaptured. External sources cannot claim this preview namespace.

To regenerate in a local checkout with a built firmware image and local
module bundles (no physical radio required):

```sh
python3 tools/k6_catalog_sim_screenshots.py \
    --bundle-root . \
    --image firmware/k6-aura/out-fd6818b/flux-fd6818b-pack.bin \
    --batch-size 18
```

The script uses the existing locally configured signing key only for the
throwaway virtual SPI library. It does not store or print any key material.
The compiler image and local module caches are generated inputs, so this
command must point at the intended build. Do not treat captures from a
different firmware image as evidence of current firmware behavior without
regenerating and reviewing them. The executable simulator can be slow during
startup and SPI page enumeration; it waits for the real firmware's Catalog
announcement and rejects unchanged frames rather than manufacturing images.

Catalog integration: the homepage cards and module detail pages show the
matching image with **SIMULATED ON-RADIO CATALOG** labeling. Modules whose
binaries differ or which have no trustworthy selection capture retain their
normal fallback preview. No module execution, firmware, or SPI storage logic
is changed by the integration.

## Running-module emulator shots (`run-manifest.json`)

`tools/k6_module_run_screenshots.py` starts each local module in its own
emulator, using the firmware's live RUN request over the emulated cable, and
keeps an LCD frame taken while the firmware reports the module running. Each
module gets a fresh virtual SPI library that holds only that binary. A module
is captured only if it stays alive and its frame differs from standby. Modules
that exit, fault, time out or never draw a distinct screen are listed under
`skipped` with the reason, and get no image. The Catalog shows these shots
first, labelled "EMULATOR · MODULE RUNNING", and falls back to the selection
shot otherwise. Both kinds are attached only when the module binary's SHA-256
matches the capture.

Limits: the emulator has no RF input, so receivers show their idle or no-signal
screens. A run shot shows that the module starts and draws, not what it does on
air. Regenerate with:

```sh
python3 tools/k6_module_run_screenshots.py --image <firmware.bin> --cable-only
```
