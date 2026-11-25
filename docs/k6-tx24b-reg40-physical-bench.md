# TX24B REG40 physical bench (BOUNDED_TX) — supervisor-owned execution only

Candidate author note (offline): this document describes the vetted
procedure. No transmission was performed from this session; there are no
serial/USB/SDR devices here. Physical execution belongs exclusively to an
independent supervisor with a fresh bounded one-shot manifest.

## Objective

Issue #26, class BOUNDED_TX: two bounded native 4800-baud FSK bursts with
REG40 fixed for each entire burst, at the single permitted conducted bench
frequency, dummy-loaded, with an independent SDR sync scorer and exact
restoration. No mid-frame register writing. No re-transmit on fail.

## Fixed bounds

- Frequency: 433500000 Hz only (`--frequency-hz` must equal exactly that;
  the harness rejects anything else before any hardware access).
- Firmware TX watchdog: max 1900 ms (`--max-tx-ms <= 1900`; firmware constant
  `TX24B_MAX_TX_MS=1900u` in `c/k6/mod/tx24b_fsk_reg40_probe.c`, armed via
  `tx_on(TX24B_MAX_TX_MS)`, so the firmware itself de-keys within 1900 ms
  even if the host disconnects).
- Bursts: exactly two; each holds one 16-bit REG40 deviation word fixed for
  its entire burst (defaults `0x3516`, `0x3540`, both from the vetted
  per-frame set). REG40 is written only between fully stopped finite FIFO
  frames, never during a frame, never inside in-flight FIFO refill or the
  status-poll loop.
- Fixture: conducted dummy load at 433.500 MHz plus a separately
  acknowledged exclusive bench lease plus a queue-lease acknowledgement
  (`--dummy-load-confirmed`, `--operator-lease-confirmed`,
  `--queue-lease-acknowledged`); any missing gate fails closed.
- Scoring: the independent SDR scorer uses public sync correlation only
  (`sync_corr >= 0.90`, zero marker errors per burst); payload bits are never
  used to locate or pass a burst. Bursts are scored independently; one burst
  failing fails the run and is never re-transmitted. Physical scores derive
  only from captured SDR IQ plus firmware confirmation
  (`score_from_sdr_observation`); synthetic fixture scores are never
  reported as real RF success, and incomplete SDR evidence never qualifies.

## Mandatory one-shot CLI (supervisor stages)

`tools/k6_tx24b_bench.py` is inert by default (no hardware on import or on
a bare run). The supervisor calls each stage exactly:

- `--preflight-only`: offline source/ABI/compiled-code check of the frozen
  probe plus the armed wrapper (`c/k6/mod/tx24b_fsk_reg40_armed.c`), with
  source SHA256 recorded. Contacts no radio. A missing toolchain or API is
  reported as `compiled_ok: False` with a named blocker, never as success.
- `--run --prefix ABS_PATH --dummy-load-confirmed
  --operator-lease-confirmed --queue-lease-acknowledged
  --frequency-hz 433500000 --max-tx-ms 1900`: the one actual supervised
  hardware experiment on `/dev/ttyUSB0` (firmware build
  `339e08a2b77c7679`, API29): live `module_capabilities()` with
  `key=None` (cable-only), fresh module serial, exact packed-slot backup
  (slot sizes capped at 16,384 B), single watchdog-bounded module run,
  independent SDR capture/scoring, exact slot + VFO restoration, de-key on
  every failure. Refuses overwrite, refuses a non-canonical port, and never
  retries. Without `--prefix` or any gate it refuses before touching hardware.
- `--verify-only --prefix ABS_PATH`: read-only exact packed module/VFO
  hashes and TX-off check. No mutation, no RF, no tuning.

Legacy `--offline` still validates the bounds, builds the two-burst plan,
scores synthetic bursts once, verifies the restored snapshot, and prints a
receipt with `transmissions: 0`. It is an offline dry-run only and is never
used as RF evidence.

## Firmware safety summary

- Two finite 33-word frames (one per burst, `TX24B_FRAME_COUNT 2u`,
  firmware return 66), each holding its REG40 word fixed for the entire
  burst (`0x3516`, `0x3540`).
- `TX24B_BENCH_ENABLE 0` / `TX24B_RF_ENABLE 0` by default: `k6_main` reports
  `tx24b inert` and returns without touching RF.
- Gated RF build requires bench + fixture + watchdog ACKs or it fails to
  compile (`#error` guards); fixed `TX24B_HZ 433500000u` or it fails to
  compile. The armed wrapper opts in read-only; the probe itself is unchanged.
- `send_one` ordering (statically enforced by test + preflight): REG40 set
  and read back before the FIFO fill with PA dekeyed; after the fill starts
  only the required `R_FIFO` initial fill, the per-burst `tx_pa(1)`, and the
  single `0x08F8` frame-start write occur; the `for(;;)` status-poll loop
  performs zero register writes; every keyed path dekeys with `tx_pa(0)`
  before returning (the next burst's leading `0x00F8`, and the final
  restore's `0x00F8`, provide the stops). No outer `tx_pa(1)` is held
  across bursts, so no REG40 write ever occurs after PA activation.
- Preflight: exact bench frequency, idle state, operator-safe interlocks,
  channel-clear RSSI check, FSK-mode check.
- Cleanup (timed): `tx_pa(0)`, exact snapshot restore in reverse order with
  read-back verification (`ret=-16` on any mismatch), then `tx_off()`.
- Single attempt: any error aborts with `no retry; verify restore`.

## Test repair note (this session)

`test_no_midframe_register_write_in_firmware` was over-broad: it rejected
every `putw` after the FIFO loop began, which also banned the required
FIFO initial fill and frame-start writes. It now asserts the exact safety
property instead — REG40 present before the fill, no `DEVIATION` after the
fill starts, no `R_GAIN`/`R_BAUD` drift, and zero `putw` inside the poll
loop — matching the proven M0 invariant (no REG40 change between `08F8`
frame-start and the next `00F8` stop). The FIFO `R_FIFO` initial fill and
the single `0x08F8` frame-start write remain explicitly required. New tests
additionally pin the mandatory stage flags, the three-gate + prefix
refusal, the offline-only preflight, the read-only verify path, the
16,384 B packed-slot cap, and the no-synthetic-PASS rule.

## Repair round 3 (blocker: REG40 written after PA activation)

- Root cause: `k6_main` held a single outer `tx_pa(1)` across both bursts
  while `send_one` wrote a fresh `R_DEVIATION` per burst, so the second
  burst's REG40 write occurred after PA activation. Fixed by moving PA
  ownership into `send_one`: each burst writes REG40 + fills its FIFO with
  PA off, keys `tx_pa(1)` only after that setup, starts the single `0x08F8`
  frame, then dekeys with `tx_pa(0)` on every completion/error path
  (stops come from the next burst's leading `0x00F8` and the final restore).
  The outer `tx_pa(1)` hold was removed; the initial
  `tx_pa(0)` and final dekey/restore/`tx_off` cleanup remain.
- Tests/preflight strengthened, not weakened: `test_no_midframe_...` keeps
  the required `R_FIFO` fill + `0x08F8` allowance and the zero-`putw`
  poll-loop ban, and now additionally pins `R_DEVIATION < FIFO-fill <
  tx_pa(1) < 0x08F8`, no `DEVIATION` after `tx_pa(1)`, at least one
  per-burst `tx_pa(0)`, and no outer `tx_pa(1)` before the frame loop.
  `preflight_check` enforces the identical ordering and refuses
  out-of-contract source with `stop: source/API unsupported`.
- The FIFO initial fill remains explicitly required (`R_FIFO` in the
  fill setup); only REG40/GAIN/BAUD drift and poll-loop writes stay banned.

## Repair round 2 (blocker: PSD peak is not sync; entry must not guess 0)

- Refused fabrication removed: `_sdr_burst_sync_estimates` no longer maps
  any `summarize_raw_iq` channel peak to a passing `sync_corr`. That helper
  is uncalibrated by contract (never an RF emissions test, never a TX
  authorization), and broadband noise or a continuous carrier can show a
  strong peak with zero public sync. The helper now returns explicit
  incomplete evidence (`0.0` / error) for every capture; the physical path
  therefore never auto-claims RF PASS. The saved raw `.npy` plus the
  uncalibrated baseline summary are the deliverables for independent
  supervisor review. `score_from_sdr_observation` stays pure: it only scores
  supervisor-supplied observations and still fails closed on missing data.
- Real entry used: `preflight_check` and `run_physical` no longer pin
  `entry == 0`. `K6_MODULE_NAME` may offset `k6_main` (often to 16), so both
  stages accept the real `k6mod.build()` entry iff `0 <= entry < len(code)`
  with even alignment, record it as `module_entry`, and pass that same
  entry to `k6mod.image`. New tests pin both properties, including a
  non-flat capture with a faked 35 dB PSD peak that must still fail.

## Repair round 4 (bounded review, no functional change)

- Re-checked the reported blockers against the frozen source: the old
  `test_no_midframe_register_write_in_firmware` log banned every `putw`
  after the FIFO loop began, which also banned the required `R_FIFO`
  initial fill and the single `0x08F8` frame-start write. The current test
  keeps the safety property (REG40 before the fill, no `DEVIATION` after
  the fill starts, no `R_GAIN`/`R_BAUD` drift, zero `putw` in the `for(;;)`
  poll loop, `R_DEVIATION < FIFO-fill < tx_pa(1) < 0x08F8`, no `DEVIATION`
  after `tx_pa(1)`) while explicitly requiring the `R_FIFO` fill. No
  weakening was introduced.
- `--run` remains a real supervisor-owned experiment (`LiveLink`,
  `mutate_library`, `run_module` on `/dev/ttyUSB0`, `RtlCapture` via
  `ctypes` `librtlsdr`, never `shutil.which("rtl_sdr")`, never a stub
  print). Because this snapshot ships no validated blind native-4800 FSK
  frame demodulator, `_sdr_burst_sync_estimates` still returns explicit
  incomplete evidence and the physical path still ends as `SDR sync
  evidence incomplete: no PASS claimed, no retry` with the raw `.npy`
  archived for independent supervisor scoring. That refusal is the honest
  hardware-enrollment blocker, not a defect to bypass with synthetic
  scores.
- Note: `c/k6/mod/tx24b_fsk_reg40_armed.c` header comment still says
  "8-frame"; the functional frame count comes from the included probe
  (`TX24B_FRAME_COUNT 2u`, return 66) and the armed macros are exact, so
  the comment is stale but harmless and left untouched (outside repair
  scope).

## Supervisor physical checklist

1. Confirm dummy load and exclusive + queue leases; choose a fresh `--prefix`.
2. Run `--preflight-only`; stop if source/API unsupported or `compiled_ok`
   is false.
3. Run `--run` with all three gates at 433.500 MHz / <=1900 ms (one shot).
4. The harness scores once from captured SDR evidence; on any fail it stops
   (no re-transmit). `provisional_rf_qualification` stays false pending the
   supervisor's independent review of the saved `.npy` + receipt.
5. Run `--verify-only`; separately compare SHA256 of all original populated
   packed KUL2 slots and original VFOs; confirm TX-off and archive receipts.

## Blockers in this session

- No hardware, serial, SDR, or network access available (by task restriction);
  physical execution not attempted and no success claimed.
- Named blind-recovery helpers (`tools/k6_dv_guard33_session.py`,
  `c/k6/mod/fsk_guard33_sotto_armed.c`, `tools/k6_fsk_sotto_sync_rx.py`)
  are absent from this offline snapshot, so no validated blind
  native-4800 FSK frame demodulator is wired in. The physical path
  therefore archives raw SDR IQ (`RtlCapture` via Python ctypes
  `librtlsdr`, never `shutil.which("rtl_sdr")`) for independent
  supervisor review and fails closed with `SDR sync evidence incomplete:
  no PASS claimed, no retry` until the supervisor scores the saved
  capture. That refusal is the honest blocker, not a defect to bypass.
- `c/k6/mod/tx24b_fsk_reg40_probe.c` narrowed from eight per-frame
  deviations to exactly two bursts (`TX24B_FRAME_COUNT 2u`, return 66) so
  the module result matches the two scored bursts; SDR scorer now gates on
  raw time-domain modulation (flat captures fail even with a strong PSD
  peak); VFO baseline corrected to live A433.500/B144.390; empty-slot30
  baselines are now really erased (`remove=True` + `mutate_library`).
- Real-RF enrollment still needs the supervisor's dummy load, leases, build
  `339e08a2b77c7679` radio, and SDR chain; until then the candidate stays
  out of hardware enrollment.
- Automated RF qualification remains unavailable by design: no validated
  blind native-4800 FSK frame demodulator ships in this offline candidate,
  so even a successful firmware run ends as `SDR sync evidence incomplete`
  pending the supervisor's independent scoring of the saved IQ. That is the
  honest blocker, stated here instead of a faked run.
