# K6 system page runtime link experiment — 2026-12-09

The system bank is the existing 400 KiB KSD1 partition at 0x19c000..0x200000.
No partition change or radio access. The previous FFT placement experiment
now has an opt-in firmware call path (`K6_SCAN_FFT_PAGE=1`). The common Rust
read-only reader delegates directory bounds and envelope verification to the
existing C `ks_entry`/`ks_validate`. It does not reset the running module or
retain a pointer across page lifetimes. The resident C capture wrapper now
returns before FFT processing, with DMA disabled, clocks restored, all RF
restoration writes attempted, and an error on a stuck DMA or reported restore
failure. The default resident FFT still exists. The page path additionally
requires the exact 2692-byte frame placement at the end of protected scratch,
rejects the CARD LINK arena-stack policy, and uses the separate LCD callback
stack without invoking LCD or live dispatch. No additional resident RAM.

## Linked size comparison

Same isolated combined Base/Designer/Scan/Data + Inbox/PWM profile, with
compact UI and full C LTO, as the prior recovery. Enable system installer in
both comparison builds; only toggle K6_SCAN_FFT_PAGE. Initial comparison
140160 vs 139616 B (544 B saved). Final comparison, after the common capture
restoration-error guard, is 140180 vs 139656 B (524 B saved). Previous build
without system installer was 138968 B (before this capture refactor).
The installer/loader overhead is not yet amortized across components. The
final page profile exceeds 122368 B release ceiling by 17288 B; no binary
emitted by design, even if a later experiment fits. Both comparisons linked
successfully. RAM audit: 11776 B arena, 5300 B main stack reservation, 276 B
RAM0 free. Earlier direct-call stack report for the FFT callback: 160 B,
excluding indirect page entry and interrupts; no measured hardware high water.

Logs /tmp/flux-fourpack-fft-page-link.log,
/tmp/flux-fourpack-fft-resident-installer.log,
/tmp/flux-fourpack-fft-page-guarded.log,
/tmp/flux-fourpack-fft-resident-guarded.log. Guarded page ELF
/tmp/flux-fourpack-fft-page-guarded.elf; exact build-bound research page
/tmp/flux-fft-page21-guarded-research.k6s. Existing pack artifacts unchanged.

49 focused tests pass: actual Rust reader linked to production C validator,
checked read failures and bad envelopes; actual Cortex-M0 capture wrapper
with modeled RF transport/snapshot and MMIO, busy timer/DMA, capture error,
restore failure; actual Cortex-M0 FFT page output parity and guard canaries;
resident SURF, inbox and API regressions; catalog rejection. No physical
capture, SPI throughput or interrupt/stack high-water qualification. The
legacy system installer does not yet provision page 21 at its non-base RAM
address. The research profile explicitly refuses emission and catalog staging.
Cable-only CRC remains integrity rather than authentication. No changes to
existing physical system bank, user storage, or UV21 promotion gate.

Next: amortize the loader and installer by measuring larger mutually exclusive
foreground pages, especially existing channel/settings/Designer rendering;
register exact page ID, destination, capacity, entry count and lease in a
shared page manifest before supporting install. Avoid loading an FFT page on
every frame if measured SPI latency is unacceptable; investigate a larger
phase-local lease where safe, not a permanent reduction in module arena.
