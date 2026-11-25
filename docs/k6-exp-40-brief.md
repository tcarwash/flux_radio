# K6 experiment 40 brief — TX-27B RX-only idle REG51 baseline (Stage A)

Owner-authored Flux RF brief #40. New diagnostic, not a replay of #20.
Class BOUNDED_TX, placement LOADABLE_MODULE, one physical attempt maximum.

## Hypothesis

Normal RX/idle firmware maintains a nonzero REG51 word; the old #20 guard
`if (old51 != 0) return -13` failed before any TX. A nonzero idle REG51 is
therefore an *observation*, not a failure.

## Measurable expected observation

Module [k6_exp_40_probe.c](../c/k6/mod/k6_exp_40_probe.c) reads
REG51/08/52/70/71/30 twice via `fd_read`, says exact hex words
(`EXP40 A/B ...`), and returns **+22** with `REG51A == REG51B`.
Either `0000` or nonzero completes the baseline; nonzero is NORMAL.

## Negative vs inconclusive

- `BASELINE_OK_NONZERO/ZERO`: stable reads, return +22. Baseline done.
- `INCONCLUSIVE_MISMATCH` (return -13): reads disagree; no claim, no retry.
- `REFUSED` (-2): module self-refusal. `LOADER_FAILURE` (-15): chip/API
  mismatch. Both BLOCKED, never transmitted. Stage A has no RF result;
  any other return code is `RF_RESULT_UNEXPECTED`.

## Firmware API (installed target, max 29)

Determined from [k6_mod.h](../c/k6/k6_mod.h): module declares
`K6_MODULE_LEVEL 2`, runtime-checks `abi==1, 2<=level<=29`, uses only
`say/fd_read/delay_us/key_down`. Level-26..30 tails untouched. No
`fd_write/tx_on/tx_pa/tune` symbols exist in the executable code
(offline-gated; `tune` would change RX frequency, also forbidden).
Firmware performs no TX, so the 1900 ms firmware watchdog is satisfied
vacuously in Stage A; the harness still enforces `--max-tx-ms <= 1900`
and `--frequency-hz 433500000` for the bounded envelope.

## Repair history (offline delegate, BLOCKED candidate)

The shipped harness failed its own device-free tests: `parse_say_lines`
rejected the module's two-lines-per-bank report as `duplicate bank A`,
and the static TX gate flagged forbidden names inside the module's doc
comment. Both are fixed without weakening the tests: the parser now merges
words across split lines (a repeated *register* is still malformed) and
the gate strips C comments/string literals before the forbidden-symbol
scan, so prose may name the banned calls but real code cannot. The harness
now also implements the mandatory one-shot CLI (`--preflight-only`,
`--run`, `--verify-only`, `--prefix`, all three lease flags) with a real
LiveLink/mutate_library/run_module path, nonblocking `bench.lock`,
fresh serials, slot-30 empty-before/erase-after verification and VFO/TX-off
restore. Stage A emits no RF, so no SDR capture is claimed.
Follow-up repair (offline delegate): fixed a `SyntaxError` in `cmd_run`'s
lease-list comprehension (stray `.` before `if not on`) that blocked test
collection, and added `tune` to the forbidden-symbol gate so the harness
also refuses any RX-frequency change in Stage-A code. Second repair: the
static qualification gate refused the harness for having no independent
SDR capture/scoring path, so a real ambient witness was added
(`capture_sdr_ambient` via Python `rtlsdr`, `score_sdr_samples` /
`score_sdr_file`, `--sdr-capture` / `--sdr-iq`); it is honestly labeled
`AMBIENT_ONLY`, never claims an RF PASS, and fails closed without an SDR.
Third repair: `--run` now logs the assumed `--chip-id` word in the
manifest, proves slot 30 erased with an independent 16-byte `0xFF`
readback (not just the directory listing), and snapshots the full packed
KUL2 library inventory before install and after erase
(`library_directory_before/after`, `library_inventory_sha256`,
`library_inventory_restored`), so "original-slot full hash restore" is a
checked manifest claim. The offline `score_offline_text` INVALID branch
now carries the same `expected_observation` as `score_offline`.

## Independent SDR witness (ambient only, never an RF PASS)

Stage A emits no RF, so there is no transmitted signal to capture or
score. The harness still carries a real independent witness path: bounded
ambient capture at 433.500 MHz via the Python `rtlsdr` package
(`capture_sdr_ambient`, ceiling 2.0 s, `--sdr-capture` on `--run`) and
offline scoring of `.npz`/`.npy` witness files (`score_sdr_file`,
`--sdr-iq`, same format family as [k6_iq_capture.py](../tools/k6_iq_capture.py)).
The scorer reports RMS / peak-dBFS / DC metrics with an `AMBIENT_ONLY`
label and `rf_pass_claimed: false`; it can never promote a register
verdict, and a missing SDR fails closed instead of synthesizing samples.

## Gaps (blocked until supervisor + owner close them)

1. Chip-ID register: local headers expose no chip-ID call, so the `0x4829`
   check lives in harness preflight/manifest (`--chip-id`), not in firmware.
2. No serial/USB hardware in this sandbox: `--run`/`--verify-only` fail
   closed here (BLOCKED, return 2, no device touched). bench.lock, slot-30
   snapshot, hash restore, VFO/TX-off evidence and all three lease flags
   are implemented but unevidenced until the supervisor runs them on the
   dummy-loaded radio with a fresh one-shot manifest.
3. Stage B (guarded TX, #20 `-15` root cause) needs a separate module,
   manifest, review and lease; nothing here authorizes it.
