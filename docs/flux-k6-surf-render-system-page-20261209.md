# Wide SURF renderer system page 22 — 2026-12-09

The existing renderer in `c/k6/mod/surf.c` is compiled as page 22, not
rewritten. The optional `K6_SURF_DRAW_PAGE=1` requires the three-page research
profile; no firmware emission or catalog promotion. The wide SURF page lease
is the top 3072 B of the arena below the 1040 B LCD callback stack reserve
(offset 7664); the 2880 B SURF state/peak prefix must fit below that address.
The synchronous close-in IQ callback may overwrite the entire page region.
Reload each draw (never cache a pointer across phases). The loader uses the
separate host callback stack; actual draw uses the ordinary module stack so
LCD flush can use its own callback stack. A missing/corrupt page aborts the
wide view through existing RF restoration and returns the negative error.

LCD glyph pointers are retained by the real host API. Pass the original
resident `GLYPHS` address to the page instead of keeping a pointer into its
transient executable memory. Bitmap pointer remains in the SURF state and
text is copied by the host. This prevents the IQ workspace from overwriting
glyphs needed by later LCD flushes. Test checks glyph pointer is outside the
page and compares the full captured glyph bytes.

## Measurements

| Combined four-pack + Inbox/PWM + system installer | MCU flash |
|---|---:|
| Resident with capture guards | 140180 B |
| Three pages | 138484 B |
| Four pages, initial | 136752 B |
| Four pages, error propagation | 136708 B |
| Four pages, persistent glyph fix | 136768 B |

Final incremental savings 1716 B, total 3412 B vs resident with installer;
14400 B above 122368 B release budget. RAM audit unchanged: 11776 B arena,
5300 B main stack reservation, 276 B free RAM0. Final page 22 envelope 2416 B
(656 B spare). Four page payloads total 6412 B. Linked ELF
`/tmp/flux-fourpack-surf-draw-glyphs.elf`; offline research bank
`/tmp/flux-fourpage-glyph-bank.YYmBm1/bank`, identity `7ee7f31e6988e769`,
SHA256 `0e6feecdd07138a12bb3a7b0c3bc04949cb725df3b3a71623818dec61d466cab`.
Final link log `/tmp/flux-fourpack-surf-draw-glyphs.log`. No radio access.

25 focused tests passed in the final glyph-safe configuration, including
actual Cortex-M0 page execution with checked C loader and identical bitmap,
text, glyphs, flush count across spectrum, waterfall, band-edge, hold/message
views; deliberate page eviction; wrong registry; missing-page receiver
restoration; resident SURF regressions and shared loader checks. Previous
combined suite passed 47 tests with a harness-only compilation failure in
missing-page test; corrected and included in final 25 passes. No physical
SPI latency, live screen stack high water or full integrated IQ transition
qualification. CRC is not authentication; provisioning remains prohibited.
