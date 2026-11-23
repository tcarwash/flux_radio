# TX-16E readback anomaly — PA-off diagnostic protocol

**2026-11-23, PST.** Preserved after initial TX16E codeword trial failed
before RF PA enable (see independent fixed protocol
`k6-tx16e-dcs-codeword-protocol-20261122.md`).

## Evidence motivating this diagnostic

The original module `c/k6/mod/tx16e_dcs_codeword.c`, code SHA256
`9275d117c800a1b45ecded0837875f9ca4fb626a8b4d66bb272b8ace373282e2`,
returned **−14** with `tx16e abort; DCS TX disabled`.
The host correctly restored original slot 30 code and VFOs.
Archived TX16E RF-IQ `tx16e-dcs-run01.npy` has **no
detectable PA carrier**, and the receipt says
`transmission_confirmed_by_firmware=false`.
This trial is an **abort**, neither successful nor evidence
that DCS waveforms cannot be transmitted.

The exception arose among source writes/readback and DCS
two-halfword writes. The live module API
`mod_fd_write` expressly refuses only 0x30/0x33/0x36/0x37
(with an exceptional constrained GP0 path), not REG_07/08/51.
Thus the original source's assumption that `fd_read(0x07)`
will always mirror the most recent bank selector/frequency word
may be inappropriate. The stock B-chip Rust DCS driver writes
REG_07 and then two REG_08 halfwords without readback.
We need **physical readback evidence before changing** source code.

## New isolated PA-off diagnostic

`c/k6/mod/tx16e_dcs_diag.c`, default inert, confirmed B-chip,
433.500 MHz and dummy-load acknowledgment. One short
`tx_on(600)` with PA explicitly OFF for its entire duration,
guarded by the existing module and host watchdog,
and a source-enforced `tx_pa(0)`. No main firmware flash,
unknown PLL or calibration changes.

Exact ordered actions:
1. Snapshot `REG_07` and `REG_51`; fail if DCS already active.
2. `fd_write(REG_07,0x0AD7)` (DCS 134.4baud clock),
   report immediate physical `fd_read(REG_07)`.
3. `fd_write(REG_08,0x0813)`, then `fd_write(REG_08,0x8763)`,
   report readback from REG_08. Readback **does not** prove
   both 12-bit halves are installed.
4. `fd_write(REG_51,0x8032)` (DCS normal+gain50),
   report `fd_read(REG_51)`.
5. Restore REG_51/07, PA OFF and TXOFF, then report
   `r07=.... r51=.... r08=.... w=1111`,
   where write flags indicate API write *acceptance*.

If the write succeeds but readback differs, that is
**not automatically** a failed hardware DCS source;
it is evidence of banked / write-only / state-dependent
register behavior that requires changed validation logic.
No RF PA is enabled, so this diagnostic **cannot confirm DCS on air**.

Cortex-M0 emulator tests assert the complete write sequence,
forced PA off, exact restoration, finite 600-ms lease,
and denial if either compile-time fixture or watchdog
acknowledgment missing.

Outside-repo wrapper:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16e-dcs-diag-paoff-enabled.c`.

Compiled diagnostic (default-off PA):
**634 bytes**, SHA256
`bab6ffa9852aca9a9f8c9c8f83cba6a9b6ff772c1d75aeebe0600bf3efc6272a`.

Host harness
`tools/k6_tx16e_diag_bench.py` retains the known
firmware/module hashes, backup, serial exclusive lock,
single one-shot transaction, SDR monitor (to detect
accidental RF), original signed slot restore and
both VFO RX restore. The scalar response is a register
diagnostic, **not a transmit success claim**.

Planned artifacts:
`tx16e-dcs-diag-paoff-run01.npy/.json`,
`slot30-before-tx16e-dcs-diag-paoff-run01.k6m`.

After hardware inspection, prepare a separate **v2** RF
protocol/source with a *new* exact code SHA and
precommitted scorer. Preserve original v1 −14
and its no-RF capture as a negative control.
