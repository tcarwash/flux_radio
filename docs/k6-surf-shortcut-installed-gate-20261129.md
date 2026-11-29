# SURF shortcut is conditional on installed module registration (2026-11-29)

## Operator observation

The real K6 on standard build `5b635b72abb0dbd9` had **no SURF**
module in its 20-object KUL2 inventory, yet the programmable BAND-short
settings selector offered **SURF**. This was reproducible from source, not
a failure to discover the SPI library.

## Root cause

Flux already supports dynamically registered native module shortcuts:
`K6_ACTION(<id>)` values 32–254 are discovered from installed KUL2
module metadata (`kl_action`) when opening native Settings, and displayed
by registered module name. Duplicate action IDs fail closed.

But the historical BAND=9 compatibility shortcut was coded separately.
Both `apply-module-key-actions.py` and `apply-band-surf-shortcut.py`
hardcoded **SURF** for 9 irrespective of presence. In the host firmware,
native SEARCH is omitted, so 9 becomes an inert fallback when SURF isn't
installed. It was nevertheless always offered when stepping the key
assignment.

## Correction

- Keep the legacy **BAND=9** association only if the installed module
  advertising `K6_ACTION_SURF_OPEN` (ID 32) is actually named `SURF`.
  Missing, duplicated or mismatched registrations must not enable it.
- Dynamic key-selection scrolling skips 9 when SURF is unavailable.
- A previously saved 9 (which can outlive module removal) is rendered
  **UNAVAILABLE** in Settings instead of misleadingly displaying SURF.
- Pressing an unavailable legacy BAND=9 does not queue a module, change
  scan, or mutate SPI. It is a no-op, preserving the user's stored setting
  so that reinstalling SURF later can restore the binding.
- The regular action ID 32 still appears automatically for an installed
  module, independent of the legacy BAND-only alias. The normal
  BAND=SCAN and SIDE1 module-dispatch handling are unchanged.
- Refresh installed registrations before dispatching the legacy BAND
  shortcut, so serial install/remove cannot leave an unsafe stale alias.

## Verification

`tests/test_k6_hotkey_fullboard.py` checks the source integration and
the compiled harness `tools/k6_hotkey_fullboard.py` includes a new
`band-missing` case with empty KUL2 and legacy BAND=9. All five compiled
cases are checked by `tools/k6_stable_release.py`: installed SURF on
legacy BAND, native custom BAND=SCAN, SIDE1 registered module, MENU Catalog
module, and missing-SURF no-op.

The exact-image standard audit **PASSED**, including the six compiled
API27/KISS/AFSK workloads, virtual KUL2 install/readback/remove, and
all five compiled hotkey cases (now including `band-missing`).
A broader focused offline test suite finished **85 passed, 1 skipped**.
Measured
minimum emulator main-stack margins: 2,912 bytes for the module
workloads, 2,352 bytes for the virtual cable. The RAM0 free region
remains **356 bytes**. Evidence:
`.local/surf-conditional/standard-audit.json`.

New standard binary:
`.local/surf-conditional/flux-standard-surf-conditional.bin`
SHA256:
`6237a5c34b843687fee3486515b9c3c86894a0c59884328e1890e9014062e5a6`.
Linked build ID `676cfb022a3e5b63`; size 120,160 bytes, 2,720 free
of 122,880 flash bytes.

## Physical flash follow-up — 2026-11-29

The user authorized replacing the previous standard build. Firmware **was
flashed** through the stock UPDATE loader using
`python3 tools/k6_install.py --port /dev/ttyUSB0 flash .local/surf-conditional/flux-standard-surf-conditional.bin`:
**118/118 KiB sent; exit status 0; restart issued**. No manual power-cycle.
The tool confirmed no key placeholder and wrote the audited bytes unchanged.
Flash log: `.local/surf-conditional/hardware-flash-20261129.log`.

After restart:
- Connected radio **reported the exact new build ID `676cfb022a3e5b63`**
  (verified through live installer status).
- RX standby idle and PTT off; battery ~7.79 V.
- Both VFO frequencies remained 446.000 MHz. A was USB after reboot
  and B FM. Immediately before flashing live status had reported A FM;
  the reboot appears to have restored an earlier persisted USB setting.
  This was documented and left unchanged.
- Live capabilities `virtual_keys` and `screenshot` were advertised.
- **All 20** existing KUL2 objects retained, including CARD LINK,
  FLUX TNC and GPS SYNC.
- Read-only post-flash 4-KiB factory calibration sector and 512-KiB
  packed library were both **byte-for-byte identical** to the verified
  private preflash SPI backup at
  `/home/tyler/flux-backups/k6-spiflash-prestandard-20261129T1355PST.bin`.
  This path must remain private; never commit the backup.
- Cooperative bench lock was released, and the final serial session closed.

The five *compiled-emulator* hotkey cases include absent SURF; the new
BAND assignment **selection text itself still needs an on-radio UI check**.
No physical PTT or modem/RF testing was performed; no module was launched.
The new image is the current installed physical radio firmware.
