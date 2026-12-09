# Shared foreground and Scan system pages — 2026-12-09

Continue using the existing 400 KiB KSD1 system bank, without touching user
storage. Research profile `K6_FOREGROUND_PAGES=1` requires the FFT research
profile and both existing channel/settings pages. It keeps the protected
11776-byte arena and rejects firmware emission and pack/catalog admission.
A shared registry (`config/k6-system-page-layout.json`) generates runtime
placements and validates complete offline bundles. It declares page 18
(channel fields, two functions) and page 20 (settings, one function) at
offset zero with 2048-byte maximum envelopes, and page 21 (FFT, one function)
at offset 8044, within the retired DMA ring. Page 19 is intentionally excluded
from this protected profile: the old 11000-byte DMA scratch plus IQ page
requires the expanded arena. This does not change the existing legacy pack.

Foreground loader refuses active/pending modules, streaming, TX/PTT, power
off, pending library/menu dispatch, and stack pointers outside the arena or
within 1024 bytes of the registered 2 KiB page region. The retired-ring
loader uses the earlier guarded acquisition handoff. Both call the same
checked reader and C validator. No pointers cached across page changes; the
low-level registered loader is unsafe and requires caller-proven ownership.
These are source and linked checks, not complete interrupt/stack high-water
qualification. Designer validation is deliberately not moved yet: cable
installation reads an uploaded theme already occupying the arena, while
foreground rendering uses that arena as stack. A larger lease needs to
account for both call paths without duplicating the parser.

## Linked results

| Profile (four-pack + Inbox/PWM + installer) | MCU flash |
|---|---:|
| All resident, guarded capture | 140180 B |
| FFT page only, guarded capture | 139656 B |
| Three registered pages, initial link | 138468 B |
| Three registered pages, final guards | 138484 B |

Final net savings 1696 B relative to all-resident with installer; 1172 B
additional relative to FFT alone. 16116 B over 122368 B release ceiling.
RAM audit: 11776 B arena, 276 B RAM0 free, 5300 B main stack reservation.
Logs `/tmp/flux-fourpack-shared-pages-link.log` and
`/tmp/flux-fourpack-shared-pages-guarded.log`. Linked ELF retained at
`/tmp/flux-fourpack-shared-pages-guarded.elf`, no emitted firmware binary.

The offline builder `tools/k6_system_page_research.py ELF GENERATED_SOURCE
OUTPUT_DIR` uses the exact linked identity and matching generated tone table.
It emits page18/20/21, a complete research bank and SHA256 receipt, refuses
unregistered/duplicate/missing pages or wrong sizes, placements, entry table,
identity or CRC. No installation command. This is still CRC integrity, not
cryptographic authentication. The historical physical installer does not
support this registered non-base page placement and must not be used.
Actual offline bank `/tmp/flux-system-page-bundle.IxzUb4/bank` build ID
`799d70707803a4f7`, pages 1596 + 1224 + 1176 = 3996 B plus directory; bank
SHA256 `e7bb5f150fd3544dc9ae9f122bf0ad196688a3289f76fa7ce60b744954f5b386`.

85 focused tests pass, including the actual linked page bank loaded by the
production C validator into Cortex-M0 modeled RAM, channel frequency/power
edit, evicting channel page with settings page, settings output, FFT, wrong
address/count refusal and exact packed bank comparison. The linked bank test
requires `K6_LINKED_PAGE_ELF` and `K6_LINKED_PAGE_BANK` env vars, otherwise
skips. Also exercised registry rejection, actual Rust reader, legacy field
renderers, capture ownership, Inbox and resident SURF regressions. Full
interactive editor flow, SPI throughput, physical stack/interrupt ownership,
authenticated provisioning and catalog acceptance remain outstanding.
No radio access; old bank and user data untouched. No UV21 promotion.
