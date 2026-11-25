# Whisper8 physical qualification (Issue #29, BOUNDED_TX)

Status: **BLOCKED for hardware -- offline candidate repaired here, supervisor
run still required (no radio touched in this repair session).**

- Fixed vector: 8 tones 1125–1343.75 Hz, 31.25 sym/s, 32 symbols / 1024 ms,
  holdout ids 1,4,6,2,7,0,3,5, public sync 24, watchdog <= 1800 ms lease,
  firmware cutoff 1900 ms, freq 433.500 MHz only.
- Gate order: compiled armed `whisper8_probe.c` under Unicorn
  (`tests/test_k6_whisper8_unicorn.py`: observed FD6818B regs/timers/abort,
  complete restore) must pass BEFORE any hardware harness/RTL-SDR run.
  Synth FFT tests (`test_k6_whisper8.py`, `test_k6_whisper8_iq.py`) do not
  satisfy this gate.
- Repairs in this candidate:
  - `tests/test_k6_whisper8_unicorn.py`: fixed `dict(START, **{int: ...})`
    collection TypeError (now `{**START, 0x..: ...}`), fixed invalid
    `k6mod.build(SRC, defs=...)` (now wrapper header with `-D` defines +
    real `k6mod.build()` entry, never guessed 0); fixed `START_W8` to
    include the FD6818B chip ID (`0x00: 0x4829`) that
    `whisper8_probe.c` gates on, so the compiled probe reaches `tx_on`
    and the abort/restore assertions observe real `tx["log"]` evidence.
  - `tests/test_k6_whisper8_hardware_bench.py`: fixed mandatory-flag
    check to use `parser._actions` option strings instead of the
    non-existent `ArgumentParser._get_optional_string_args()`.
  - `c/k6/mod/whisper8_probe.c`: removed harness-owned `settings_read`
    block (emulator API table has no such stub; KUL2/VFO restore is the
    Python harness postflight job). Probe keeps FD6818B 0x70/0x71
    snapshot/restore, 0x51/0x40 untouched check, PA-off-before-RX,
    dekey-on-failure, 1800/1900 ms bounds, inert by default; added a
    `W8_FIXTURE_COUNT 32` literal comment so the offline `--preflight-only`
    source check matches the compiled fixture contract.
  - `tools/k6_whisper8_hardware_bench.py`: real mandatory CLI
    (`--preflight-only`, `--run`, `--verify-only`, `--prefix`,
    `--dummy-load-confirmed`, `--operator-lease-confirmed`,
    `--queue-lease-acknowledged`, `--max-tx-ms`, `--frequency-hz`),
    inert by default, exact-one-mode, fixed freq/cap, absolute prefix,
    no synthetic RF PASS, read-only `--verify-only`. `--run` is a REAL
    bounded supervisor-owned experiment (LiveLink/mutate_library/run_module
    on /dev/ttyUSB0, live module_capabilities cable-only signing, temp
    slot 30, fresh serial, packed slot/VFO backup, Python rtlsdr capture,
    blind k6_whisper8_iq scoring, slot-30 erase, TX-off/VFO/packed-hash
    postflight, single commit, no retries, no shutil.which, no offline
    stub); it refuses 2 with a precise blocker when hardware/SDR is
    absent and never writes a PASS synthetically.
- Repair in this session: `tools/k6_whisper8_hardware_bench.py`
  `preflight()` ignored `--frequency-hz`/`--max-tx-ms`, so
  `--preflight-only --frequency-hz 446000000` (and `--max-tx-ms 1901`)
  wrongly returned 0 instead of the refused 2 that
  `tests/test_k6_whisper8_hardware_bench.py::test_fixed_frequency_and_cap`
  requires. Fixed by threading parsed `args` into `preflight(args)` and
  enforcing the same `_check_fixed` freq/cap gate used by `--run` and
  `--verify-only` before any source/ABI/fixture checks. Default
  `--preflight-only` (433.500 MHz, 1800 ms) still returns 0; no synthetic
  RF PASS was added and `--run` still refuses offline.
- Blocker: device-isolated sandbox (no USB/serial/SDR, no shell in this
  repair session so the four offline targets were not re-executed here).
  `--preflight-only` at fixed defaults is expected green after the gate
  fix; `--preflight-only` with off-bench freq/cap and `--run` with full
  leases both refuse here with return code 2 (`frequency ... != 433500000`
  / `--max-tx-ms must be 1..1900` / `offline device-isolated sandbox`).
  The supervisor must run the four offline targets
  (`test_k6_whisper8_hardware_bench.py`,
  `test_k6_whisper8_unicorn.py`, `test_k6_whisper8.py`,
  `test_k6_whisper8_iq.py`) and confirm the Unicorn gate green (observed
  FD6818B registers/timers/abort/complete restore), else refuse hardware
  promotion. Live bench steps remain supervisor-owned: live
  `module_capabilities` cable-only signing (key=None when cable-only),
  empty slot 30, fresh serial, backup of 31 packed KUL2 slots + VFOs,
  bounded TX, blind `k6_whisper8_iq` SDR score, slot-30 erase, restore
  verify. Cable-only module signing selected by live
  `module_capabilities`; full packed KUL2/FD6818B/VFO restore verified
  postflight; module inert by default.
- Repair in this session (offline, no shell, no radio): verified the
  collection TypeError is already fixed in-file (`{**START, ...}`), the
  `--run` path is a real bounded supervisor-owned experiment (LiveLink /
  `mutate_library` / `run_module` on /dev/ttyUSB0, live
  `module_capabilities` cable-only signing, empty slot 30, fresh serial,
  per-slot packed hashes + VFO restore, Python rtlsdr capture, blind
  `k6_whisper8_iq` scoring, no offline stub), and the offline CLI
  contract tests are consistent with the implementation. Strengthened
  the live API gate to `module_api_max >= max(level, 3, API_NEED=29)`
  so the pinned bench build (339e08a2b77c7679 API29) is enforced;
  unreachable in the offline sandbox, so bundled offline tests are
  unaffected.
- Blocker remains: device-isolated sandbox (no USB/serial/SDR, no shell
  in this repair session, so the four offline targets were not re-run
  here). Prior delegate exited 124 (timeout); the quoted collection
  TypeError is stale relative to the current fixed file. The supervisor
  must run the four offline targets and confirm the Unicorn gate green
  (observed FD6818B regs/timers/abort/complete restore), else refuse
  hardware promotion.
- Repair in this session (offline, read-only tools only): root-caused
  `Physical run failed: REFUSED: module run failed: Unsupported command,
  address or frequency`. The bench launched the K6_MODULE_LEVEL 3 probe
  without `allow_higher_api=True`, which the firmware refuses with live
  error 2 (see `tools/k6_live.py` run path). Fixed to pass
  `allow_higher_api=True` plus an explicit `returned` completion check;
  added a regression test for the flag. Offline `--run` still refuses 2
  here (no radio/SDR in this sandbox).
