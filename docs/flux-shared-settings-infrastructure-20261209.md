# Shared Flux menu and settings infrastructure — 2026-12-09

Scope: first shared settings/menu boundary, K6 reference first; do not
promote UV21 or any new firmware/catalog. `config/flux-settings.json` is the
single descriptor for all 58 settings, stable page-20 IDs, original labels,
seven groups/order, scalar edit domains/floors, editor kind, and Designer
capability. The existing settings formatter builder now consumes those IDs.
`tools/flux_settings_schema.py` generates a C header (checked by build), and
`flux_settings_menu.h` gives C consumers capability-filtered group traversal
and labels. K6's generated Rust enum uses explicit stable IDs and generated
labels/groups. The source overlay checks old group/label/ID order and scalar
rules before replacement. No changes to persisted setting formats.

`c/common/flux_settings.c` provides pure setting adjustment/floor and
menu event/action policy. K6 delegates fixed scalar ranges and toggles;
existing backend owns dynamic power/step/tone domains, boot-sound/CW guards,
module assignment catalog, theme presence, dedicated text/digit editors,
actual apply, save, rollback, RF effects and reset. Single/repeat and special
editor behavior are retained. The same C code runs on native/M0/M4; UV21
adapter not installed yet. This is a shared policy layer, not full shared
application state or a completed portable settings UI.

`K6_SHARED_SETTINGS=1` is opt-in for the five-page research profile.
`K6_SETTINGS_FIELD_TABLE=1` additionally experiments with a compact K6-only
primitive accessor table for 38 getters and plain setters. It uses actual
Rust `offset_of!` plus compile-time field type/offset checks, a private
constant table, and exact old primitive casts. No external offsets or
persistent layout dependency. Side-effecting setters and explicit TX/
calibration writes stay in original typed backend arms. This experiment does
use narrowly scoped unsafe Rust field access; not admitted to normal builds.

## Matched link results

| Five-page + Inbox/PWM profile | MCU flash |
|---|---:|
| Prior five-page baseline | 136024 B |
| Shared settings/menu engine | 136352 B |
| With compact backend field table | 136116 B |

Field table recovers 236 B vs first shared build, but final is still 92 B
larger than the prior five-page baseline (13748 B over 122368 B release
ceiling). Do not claim net savings or promote the slower/larger experimental
profile. Protected arena 11776 B, main stack reservation 5300 B, RAM0 free
276 B (audit passed). Both links refused emission as intended. Exact linked
ELFs `/tmp/flux-fourpack-shared-settings.elf` and
`/tmp/flux-fourpack-settings-field-table.elf`; logs
`/tmp/flux-fourpack-shared-settings.log` and
`/tmp/flux-fourpack-settings-field-table.log`. Generated C metadata macros
and header-only C group adapter were added after link; they are not consumed
by the K6 linked policy and add no runtime code in that configuration.

## Validation

35 tests pass: native and actual Cortex-M0/M4 execution of scalar domain and
menu action parity against independent old policy, invalid IDs and edge
values, exact original group order/Designer filtering, C labels, stable page
IDs and formatting regressions, plus exact generated field-map native Rust
checks against actual compiled Settings type. Run
`K6_SETTINGS_GENERATED=<linked generated Aura root> python -m pytest -q tests/test_flux_settings.py tests/test_k6_settings_page.py tests/test_k6_system_page_layout.py`.
This does not establish integrated firmware interactive behavior, physical
stack/timing, or UV21 settings parity. Existing default/catalog unchanged;
no hardware contacted.

## Next larger step

The present engine retains the expensive target-side dedicated editor and
value presentation branches. Next consolidate the entire settings view model
and specialized text/numeric editors using portable bounded records, then
measure an integrated settings foreground component rather than individual
scalar helpers. Keep the persistent state and typed hardware actions resident;
shared schema can generate dispatch and editor binding across targets. Avoid
adding a second page read to every key unless measured latency and a safe
recovery path justify it. Full settings and menu application remains a
multi-KiB target, but the current step establishes the policy contract rather
than claiming that gross symbol size is removable.
