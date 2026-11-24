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
- Dummy load + independent SDR observation required: `--confirm-dummy-load`,
  `--confirm-sdr`, `--confirm-watchdog` must all be present before `--execute`
  does anything; without them the harness only prints an offline manifest.
- Inert by default: firmware `TX27_BENCH_ENABLE=0` returns -9; RF needs
  `TX27_BENCH_ENABLE + TX27_FIXTURE_ACK + TX27_WATCHDOG_ACK` at compile time.
- RX-only paths are untouched: this probe never widens receive-path write
  permissions; level-2 `fd_write` refusals on state/PA registers still hold.

## Supervised run (PHYSICAL EXECUTOR owns the radio)

1. Fit dummy load, park VFO at 433.500 MHz, start independent SDR capture.
2. Supervisor reviews this doc + source, then creates a fresh bounded
   one-shot manifest: `python3 tools/k6_tx27_reg51_bench.py
   --frequency-hz 433500000 --max-tx-ms 1900 --manifest-out manifest.json`.
3. Only then, attended, run the single shot with all confirmations.
4. Postflight must show exact restore: REG_51 / REG_08 / REG_52 / REG_70 /
   REG_71 / VFO (`rx_hz`) / slots identical to pre-TX snapshot, TX/PA off
   (`verify_postflight` raises on any mismatch). Any abort restores RX and
   keys down via the timed `done:` cleanup path.

## Offline verification (this session)

- `tests/test_k6_tx27_reg51_bench.py` only: CLI bounds, budget fit,
  REG_51 encode round-trip, postflight logic, fail-closed execute,
  firmware inert/bounded source guards. No hardware, no serial, no network.

## Blockers

- No serial/USB devices are exposed in this sandbox and no shell tool is
  available, so no physical run was attempted or claimed. Physical execution
  is blocked pending an independent supervisor run.
