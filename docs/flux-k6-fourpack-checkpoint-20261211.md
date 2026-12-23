# Experimental K6 checkpoint reference

The tested source is on the annotated tag `k6-fourpack-bench-20261211`, commit `f958b65c282d72283167d6764e9a0dbcc976b54f`. This is a reference, not a merge or a claim that main produces the same image. Main and the research branch have diverged, with 29 conflicted files in a trial merge. Preserve both until integration and regression testing are complete.

# K6 FD6818B experimental four-pack checkpoint — 2026-12-11

Owner accepted physical display after installation of build 6790227b0306882d.
Base + Scan + Designer + Data; no Sotto or OTA. KUL2 packed storage,
V2-only serial, current module envelopes, v9-only themes, hardware configurable
FSK, five build-bound SPI system pages. Legacy fixed-frame FSK removed.
Extended IDs 0–254 (255 sentinel), max 126 allocated objects at 4 KiB granularity.
Module browser caches six visible names. Old objects retain their IDs.
Theme selection uses spare settings bits; old selections may reset to factory.
Not a general release admission; no claims for FD6818 or UV21 on this image.

## Exact reference
- Linked MCU: 122312 bytes; release ceiling 122368 (56 bytes spare).
- Build 6790227b0306882d.
- ELF SHA256: 4ecd05bf13bcc6897553e7bddb3704fb5d01079426e6e3e0b49829c672d770b2
- MCU binary SHA256: b7adcf2644935f143ce96c7bdc3da877717f35103df84c24c8d1eef5b31cd3de
- System bank SHA256: 345cb7894a65987542e855bef49182758c243d7d2bad5a6938f45d4b1f8c7fbc
- Arena: 11776 at 0x200017b8; stack reservation 5468; RAM0 spare 396.
- Target Aura revision c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac;
  Sotto submodule 7715cecc0e6b3f2fbacdd17260026e12a952037a.
- 59 targeted tests passed, 17 skipped, 15 deselected, 4 xfailed.
  Exact compiled emulator installed and ran IDs 32/100/253, installed
  and read back theme 254. Native typed object tests passed.
- Physical flash: initial control ACK timeout after RAM-only reset;
  recovered valid UPDATE handshake, paced 32-byte transport, all 120
  pages acknowledged, correct reported build, all five system pages
  read back (16384 bytes). Temporary module ID 253 returned 42 and
  was removed. Theme ID 32 installed and read back. All 32 previous
  objects preserved; now 33, factory calibration unchanged; TX off.
  User reported it looks great. Physical browser navigation, theme
  selection and RF FSK transfer not individually qualified.
- Backup, binary, and bench receipt kept privately on bench host.
  No private SPI snapshots or calibration contents committed.
- Research catalog remains non-admitted. Do not automatically flash.

## Rebuild reference
Use the three-pack size profile environment as a base, resolve all four
packs, remove K6_SIZE_PROFILE (three-pack-only policy), and set:

```python
import os, subprocess, json
from k6_size_profiles import PROFILE, build_environment
from k6_feature_packs import resolve, DEFAULT
p = resolve(json.loads(DEFAULT.read_text()), ['base','scan','designer','data'])
env = build_environment(os.environ, PROFILE, p['cargo_features'])
env.pop('K6_SIZE_PROFILE', None)
env.update(K6_FSK_RX_SERVICE='1', K6_CONFIG_FSK='1', K6_CURRENT_FSK='1',
           K6_SCAN_FFT_PAGE='1', K6_SURF_DRAW_PAGE='1', K6_SHARED_SETTINGS='1',
           K6_SETTINGS_FIELD_TABLE='1', K6_SHARED_EDITORS='1',
           K6_SHARED_SETTINGS_VIEW='1', K6_LIVE_SYSTEM_RESEARCH='1',
           K6_UNIFIED_BULK='1', K6_LIVE_V2_ONLY='1', K6_CURRENT_MODULES='1',
           K6_THEME_V9_ONLY='1', K6_SHARED_WEAR_LEVEL='1', K6_EXTENDED_IDS='1')
subprocess.run(['sh','firmware/k6-aura/build-fd6818b.sh'], env=env)
```

Research build exits nonzero deliberately after linked ELF, not installable
firmware. Generate matching pages using tools/k6_system_page_research.py
with --surf-draw --theme-page; catalog with tools/k6_resident_catalog_research.py
--data. Requalify exact artifacts before any physical write. Build identity
may differ after source/checkpoint metadata changes. Keep the actual tested
binary and matching bank/receipt together.
