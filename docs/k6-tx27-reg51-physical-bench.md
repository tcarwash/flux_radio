# K6 TX-27 REG_51 signed frequency-step physical bench (Issue #20, BOUNDED_TX)

One-shot dummy-loaded low-power bounded signed REG_51 subaudio
frequency-step experiment at 433.500 MHz, RF observed through an
independent SDR.

## Safety contract (non-negotiable)

- Fixed frequency only: 433.500 MHz (`--frequency-hz 433500000`). Any other
  value is refused by the harness and by the firmware (`#error`).
- Strict 1900 ms TX watchdog: harness `--max-tx-ms` must be 1..1900; the
  firmware keys up with `tx_on(1900)` so the core keys down at lease expiry
  even if the host disconnects. Nominal on-air sequence is ~715 ms.
- One shot, no unattended repeats: harness manifest records
  `one_shot=true, repeats=1, repeats_allowed=false`. No loop/retry flag exists.
  The supervisor calls each stage explicitly; `--run` performs exactly one
  install, one `run_module`, one erase, and never retries a lost ACK.
- Dummy load + operator lease + queue lease required: `--dummy-load-confirmed`,
  `--operator-lease-confirmed`, `--queue-lease-acknowledged` must all be present
  before `--run` touches hardware; without them the harness refuses TX.
- Inert by default: on-disk firmware `TX27_BENCH_ENABLE=0` (plus
  `TX27_RF_ENABLE=0`, `TX27_FIXTURE_ACK=0`, `TX27_WATCHDOG_ACK=0`) returns -9.
  The supervisor alone compiles the armed build with explicit `-D` flags for
  `TX27_BENCH_ENABLE=1`, `TX27_RF_ENABLE=1`, `TX27_FIXTURE_ACK=1`,
  `TX27_WATCHDOG_ACK=1`.
- Idle REG51/REG52/REG70/REG71/REG08 (`old08`) are snapshotted BEFORE
  `tx_on`, ahead of the `0x0FFF`/`0x87FF` writes. Cleanup dekeys first
  (`tx_pa(0)`, `tx_off`), polls `R_STATE` bit 1 clear for at most 50 ms,
  then restores the word/registers (CTRL last); each restore failure sets
  a bit in the `tx27 abort; RX restored f=` mask while the return stays
  `-15`, and the postflight re-verifies REG51/REG08/REG52/REG70/REG71,
  VFO, and TX/PA off.
- RX-only paths are untouched: this probe never widens receive-path write
  permissions; level-2 `fd_write` refusals on state/PA registers still hold.

## Supervisor stages (PHYSICAL EXECUTOR owns the radio)

1. Fit dummy load, park VFOs (A 433.500 FM wide / B 144.390 FM wide), start
   independent RTL-SDR capture. Enrolled radio: `/dev/ttyUSB0`, installed
   build `339e08a2b77c7679`, protocol 5, API29, cable-only (`key=None`)
   with `module_api_max >= 3` (probe minimum), temporary slot 30 empty,
   31 original populated packed KUL2 slots (each at most 16384 bytes).
2. Independently review this doc + frozen source, then preflight (no radio):
   `python3 tools/k6_tx27_reg51_bench.py --preflight-only`.
3. Attended, run the single shot:
   `python3 tools/k6_tx27_reg51_bench.py --run --prefix ABS_PATH --dummy-load-confirmed --operator-lease-confirmed --queue-lease-acknowledged --frequency-hz 433500000 --max-tx-ms 1900`.
   The harness snapshots per-original-slot packed hashes (compares blobs, not
   the raw bank SHA), requires VFO A 433.500 FM wide / B 144.390 FM wide,
   installs the armed probe into slot 30 with a fresh serial and real
   `k6mod.build()` entry, starts the RTL-SDR child capture so the ~725 ms
   on-air sequence falls inside the capture window (a supervisor-provided
   `prefix/iq.npy` is used as-is instead; otherwise the harness tries the
   Python `rtlsdr` package, then ctypes `librtlsdr.so.0` as proven in
   `tools/k6_rf_matrix_capture.py`, then the `rtl_sdr` binary as a last
   resort — the binary is never a hard requirement, and an open/launch
   failure of one backend falls through to the next instead of aborting),
   runs the module once
   (expects exactly `22` plus a `tx27 ok` report; inert `-9` or any
   busy/restore mismatch FAILs), stops/converts the capture, scores the
   9-step signed staircase via FM instantaneous-frequency derivative (sign
   + ordering; unknown/zero-dim or prepacked-fixture IQ is
   RF-not-qualified),
   independently erases slot 30, then verifies all original hashes, VFO/mode,
   and TX off. Every failure path stops the capture child, records TX state,
   and erases slot 30 once with a fresh serial only if the install had
   committed — never a retry of the failed operation.
4. Read-only re-check (no mutation, no RF):
   `python3 tools/k6_tx27_reg51_bench.py --verify-only --prefix ABS_PATH`.

## Offline verification (this session)

- `tests/test_k6_tx27_reg51_bench.py` only: CLI bounds, budget fit,
  REG_51 encode round-trip, postflight logic, fail-closed execute,
  firmware inert/bounded source guards, three supervisor stages, REG08
  save/restore, SDR scoring accept/reject. No hardware, no serial, no network.

## Blockers

- No serial/USB devices are exposed in this sandbox and no shell tool is
  available, so no physical run was attempted or claimed. Physical execution
  is blocked pending an independent supervisor run on the enrolled radio.
  The supervisor host must provide one independent SDR backend (Python
  `rtlsdr`, `librtlsdr.so.0`, or the `rtl_sdr` binary) or a pre-captured
  `prefix/iq.npy`; without any of these the harness fails closed with
  RF-not-qualified and no PASS is claimed.
