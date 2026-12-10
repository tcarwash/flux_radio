# Designer parser page 23 — link-only migration, 2026-12-09

The `K6_THEME_PAGE=1` research profile requires all four earlier pages,
Designer and KUL2. All KUL2 theme-open call sites (boot, foreground selection
and rendering, cable installation and removal) use the existing parser
compiled into page 23; the generated resident `open` is disabled. The
small widget geometry and spans drawing stay resident. The shared loader
accepts checked read callbacks so App and early boot storage can share it.
Page 23 is linked at arena base + 16, envelope <=4096 B. The dedicated
parser lease rejects insufficient foreground-stack separation or unknown
MSP range; on the main/cable stack it borrows the upper arena after the
caller has released other ownership. This is a static guard, not measured
physical stack high water. Foreground call uses existing idle guard.

The smaller migration reuses the already-verified cable KM_READY path and
normal KUL2 `packed_theme` publisher. `theme-stage-copy.rs` checks exact
header, size, slot, tag and inner length; stages the original envelope in
reserved SPI sectors (only enough sectors for this envelope), compares all
bytes before relinquishing upload RAM, validates through bounded SPI reader,
restores original bytes, checks header/tag equality and verifies original tag
again before passing the original payload to the unchanged publisher. No
new ingress, replay policy or user-store writer. On any failure no publish.
Volatile transaction only; no boot-time authorization from staging bytes.
Requires exclusive cable/flash lease and unchanged existing replay check.
No arbitrary upload extension, no change to accepted K6T schema. The
research path additionally requires level1, as emitted by the theme tools.
C parser-independent tag checker tested in CRC and keyed host harnesses;
CRC does not authenticate. Maximum 8216-byte envelope copy/restore tested
with a synthetic structurally invalid payload and mocked parser; actual
K6T inner validation separately tested with real Rust parser. Full physical
end-to-end cable/boot/draw path not qualified. Parser trap on unexpected
panic is research-only. Legacy installer still erases all 100 sectors and
is not admitted for this five-page layout. No installable firmware emitted.

## Measurements

| Four-pack + Inbox/PWM + installer | MCU flash |
|---|---:|
| All resident | 140180 B |
| Four pages (glyph-safe) | 136768 B |
| Five pages, initial | 136008 B |
| Five pages, final tag recheck | 136024 B |

Final savings 744 B incremental, 4156 B against resident with installer;
13656 B above 122368 B release budget. No resident copy of theme_reader::open
in final ELF. RAM audit unchanged: arena 11776 B, main stack reservation
5300 B, RAM0 free 276 B. Page 23 envelope 3624 B; 472 B spare in lease.
Five page payload total 10036 B. ELF `/tmp/flux-fourpack-theme-page-guarded.elf`,
build `662a52b17869fb5c`, bank `/tmp/flux-fivepage-theme-bank.6TdqjB/bank`,
SHA256 `8bd592f1f961a4e3b7f59eb2a36e787dfc6b75f3c60d51a690ff7631dddcc299`.
Build log `/tmp/flux-fourpack-theme-page-guarded.log`.
124 focused tests passed including actual Rust stage helper with production
C verifier (keyed/CRC), simulated page eviction, partial writes, failed reads,
corruption on restore, invalid headers/slots, max envelope and canaries;
existing streamed stage, parser ARM parity, loader and theme regressions.
Additional registered page completeness test passed. Physical SPI latency,
stack/interrupt high water, recovery-safe authenticated system installation
and catalog approval outstanding. No radio access. No net savings claimed
for the separate streamed staging implementation.
