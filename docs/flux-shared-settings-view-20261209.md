# Shared settings presentation — 2026-12-09

`K6_SHARED_SETTINGS_VIEW=1` is gated on the previous shared editors/field
adapter/five-page research profile. The original page 20 scalar formatter
is extracted into `c/common/flux_settings_view.c` using the stable shared
setting IDs. K6 page wrapper retains its legacy format unless the exact
linked ELF contains the `flux_settings_view_v2` marker. The offline bank
builder selects the extended variant using that marker. Existing catalog
is unchanged. Extended page has the same four-register ABI and fixed 32-byte
output buffer; no hardware pointers or retained references.

Consolidates active-editor display, stored battery voltage, offset and APRS
frequency, CTCSS/DCS (including inversion), coordinate presentation, chip ID,
reset confirmation, APRS booleans and text handling. Portable format uses
canonical values and resolved auxiliary units. Device/catalog-dependent
labels (theme, module assignment, band lock, APRS symbol, about) remain
resident, as do stored text byte-to-character conversion and its existing
truncation policy. K6 arrows and cursor now use the active editor kind;
existing list renderer and pixel geometry remain unchanged. No change to
persistent settings, typed RF/calibration actions or menu event policy.

## Matched measurements

| Profile | MCU flash |
|---|---:|
| Resident + installer control | 140180 B |
| Five-page baseline | 136024 B |
| Shared metadata/menu + field table | 136116 B |
| Shared specialized editors | 134680 B |
| Extended settings presentation | 133860 B |

Incremental savings 820 B, net 2164 B versus five-page baseline, total 6320 B
versus resident control. Remaining 11492 B above 122368 B release ceiling.
RAM0 free 396 B, stack reservation 5300 B, protected module arena 11776 B;
RAM audit passes unchanged. Page 20 envelope 1628 B, 420 B spare in existing
2048 B lease. Five-page payload sum 10440 B. Linked ELF
`/tmp/flux-fourpack-settings-view.elf`, build ID `1a2581c95e3010ce`, bank
`/tmp/flux-settings-view-bank.ft6ybB/bank`, SHA256
`5de9a392825cca79bf52094e77be82aa8db93eaae4082e30e33c78d5bec55bf8`.
Build log `/tmp/flux-fourpack-settings-view.log`. No installable image.

71 focused tests pass (log `/tmp/flux-settings-view-tests.log`): native and
Cortex-M4 portable formatter, actual build-bound page 20 on Cortex-M0 via
production C page validator, exact five-page bank reconstruction, canaries,
legacy scalar formats, extended value parity, wrong IDs/aux, extreme integer
inputs, eviction by channel page/reload, previous editor/menu/field table
and loader regressions. The new code does not provide full UV21 UI support
or integrated interactive pixel parity. Additional stored values now depend
on page 20 being available; page load failure displays PAGE MISSING. Physical
SPI read latency and stack high water remain unmeasured. Page loaded per
formatted row, not cached across other page users. Keep this link-only until
recovery-safe provisioning and integrated physical qualification.

Next evaluate a common list rendering/view geometry engine across settings,
channel manager, contacts and launcher; then prioritize larger programming/
live control or foreground application boundaries. Do not trade module
scratch, feature coverage or safety to achieve flash budget. No radio I/O.
