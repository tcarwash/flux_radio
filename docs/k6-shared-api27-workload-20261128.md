# K6 resident API27: module, stack and cable workload qualification

**Offline emulator-only follow-up, 28 November 2026. Not qualified for
hardware, flashing, RF transmission, standby, or normal release packs.**

The earlier resident probe at `5b0a84b1` proved that one 976-byte
`K6_SHARED_RESIDENT` fits main SRAM, and `5861c77d` made the Rust
API27 packet mailbox reference its first 708 bytes. `2a6021dc` covered
basic VFO keys and an initial cable handshake. This pass exercised normal
KUL2 module loading, module stack switching, the actual API27 callbacks,
real cable commands, and in-memory module installation/readback.

## Important integration mismatch found and corrected

The initial generated-copy image linked Rust API27 and reported an API27
module table, but had retained the pre-API27 C loader. A legitimate
level-27 module was rejected with `KL_BAD_HDR` (`r=-2`). The ELF budget
could not detect that semantic mismatch. A second stale artifact reported
`module_api_max=25` over the cable even though the Rust table was 27.

The isolated experiment now has matching C loader gates
(`K6_MODE_REGISTRY=1`, `K6_PACKET_MAILBOX=1`) and reports API27 in the
versioned cable capability record. The C loader was compiled using
`KM_CABLE_ONLY=1` and CRC32 authentication **only for simulation**; no
private signing key was read, required or changed. Production must use the
normal keyed build pipeline and its matching feature gates.

Tools:
- `tools/k6_shared_api27_c_loader_probe.py` — guarded copied-archive C loader rebuild.
- `tools/k6_shared_api27_caps_probe.py` — guarded copied-generated CPS level fix.
- `tools/k6_shared_api27_probe_overlay.py` — now skips an already complete
  API27 overlay rather than reapplying and duplicating API-level clauses.
- `tools/k6_shared_api27_module_scenarios.py` — real compiled module load and
  dispatch, continuous stack-pointer sample gate, API27 mailbox callbacks.
- `tools/k6_shared_api27_cable_scenarios.py` — actual serial/CPS requests and
  optional in-memory KUL2 upload/readback, using the real install client.

## Compiled-image measurements

| Metric | API27 copied image |
|---|---:|
| Binary size | 122,016 bytes |
| Application flash limit | 122,880 bytes |
| Free flash | **864 bytes** |
| Free RAM0 | 356 bytes |
| Module arena | 11,776 bytes |
| Linked main stack | 5,244 bytes |
| C shared service | 976 bytes |
| Rust mailbox duplicate | None |
| Real linked API27 callbacks | 6 |

The copied build's flash size and linked SRAM footprint did not change
when the C loader and CPS capability record were corrected.

## Three actual module executions

Each scenario installed a CRC-checked test module into a fresh simulated
KUL2 bank, booted a full Unicorn Cortex-M0 K6 board, and launched the
installed slot through the host's real `PENDING_LIB_SLOT`/library loader.
The suite checks actual expected module return diagnostics, counts
`km_run_on_stack` entries, and samples SP on SRAM writes *during* the run.
An end-only paint watermark is not sufficient: the firmware can repaint
stack memory during module lifecycle operations.

| Scenario | Normal return | Module-reported stack free | Main-stack SP margin observed |
|---|---:|---:|---:|
| HOST PROBE: scratch + LCD callbacks | 42 | 3,796 B | 2,644 B |
| KISS PROBE: serial byte, binary frame | 0 | 3,796 B | 2,644 B |
| API27 AUDIT: native Rust/C packet ring | 27 | 3,796 B | 2,644 B |

The API27 module verified `mb_version=1`, an empty TX descriptor,
non-TNC stage refusal (`-9`), a full publish/take RX roundtrip, consumed
RX-frame nonreplay, and retained the C resident LOW BATTERY notification.
No CPU faults, shutdowns or observed stack-pointer entry into the static
resident allocation. Source fixtures perform no RF or PTT operations.

This validates only these bounded modules; larger Sotto and modem RX/TX
workloads with concurrent IRQ and DMA remain unqualified.

## Real cable protocol in virtual hardware

The actual client completed a cable handshake, K6CP capability query,
INFO, replay serial watermark, KUL2 directory read and END. API ceiling
was **27** and the protocol was version **5**. The read-only session
sampled a 4,124-byte main-stack margin.

A separate **virtual-only** test uploaded a CRC-checked 252-byte HOST
PROBE module in five cable chunks. The final response indicated
`KM_READY=3` and 252 bytes installed; the KUL2 library readback matched
the entire image byte for byte. The lowest sampled main-stack margin
during that sequence was **2,940 bytes**. The module installation writes
only the in-memory flash of the test `K6Board`; it does not write any
physical SPI flash or permanent user storage.

The real resident battery path still boots in the full emulator and
publishes one trusted notice, without a CPU fault.

## Reproduction

Start from the existing **copied** resident firmware probe, *not*
`firmware/k6-aura/build/aura-fd6818b-port`. Use a fresh destination whose
basename begins `aura-shared-stack-api27-copy-`.

```sh
cp -a --reflink=auto /path/to/aura-resident-probe-copy \
    /path/to/aura-shared-stack-api27-copy-repro

python3 tools/k6_shared_api27_probe_overlay.py \
    /path/to/aura-shared-stack-api27-copy-repro
python3 tools/k6_shared_api27_c_loader_probe.py \
    /path/to/aura-shared-stack-api27-copy-repro --sim-only
python3 tools/k6_shared_api27_caps_probe.py \
    /path/to/aura-shared-stack-api27-copy-repro
```

Rebuild the copied Aura `cargo build --offline --release --target
thumbv6m-none-eabi` with
`blowfang-host,fd6818b,lean,spilib,txdog-quiet`, the exact resident
probe `RUSTFLAGS` from
`docs/k6-shared-resident-probe-20261128.md`, **plus**
`--cfg k6_mode_registry --cfg k6_packet_mailbox --cfg k6_shared_resident`.
Extract `IMAGE` with `llvm-objcopy -O binary ELF IMAGE`; then run:

```sh
python3 tools/k6_shared_api27_link_gate.py ELF IMAGE
uv run --no-project --offline --with unicorn --with numpy \
    python3 tools/k6_shared_api27_module_scenarios.py IMAGE ELF
uv run --no-project --offline --with unicorn --with numpy \
    python3 tools/k6_shared_api27_cable_scenarios.py IMAGE ELF --install-virtual
uv run --no-project --offline --with unicorn \
    python3 tools/k6_shared_resident_probe_sim.py IMAGE ELF
```

All scripts require matching ELF/image or fail closed. Do not flash the
copied CRC-only image to a radio; its authentication and software stack
coverage are not a substitute for hardware qualification.

## Regression results

Sixteen related test suites passed with **144 passed and 23 skipped** in
the standard Python environment. The optional full-board Unicorn and
virtual cable/install runs were executed separately and passed. The
linked-ELF gate, Cortex-M0 compilation and pure host tests also passed.

## Follow-up: virtual modem/USART1 stress and size profiles

The same compiled API27 image now passes six real module-dispatch
scenarios including a 64-byte ordered UART IRQ test and a 128-bit
virtual AFSK burst with simultaneous UART input; no CPU faults,
stack-boundary violations, or unkey errors were observed. An isolated
Designer-disabled experimental variant provides 8,500 bytes of flash
headroom but removes native Designer functionality; default firmware
is unchanged. Full details and exact profile evidence:
`docs/k6-api27-modem-irq-and-flash-profile-20261128.md`.

## Open release blockers

The linked image leaves only **864 bytes of flash**. Any VFO, LED,
standby or KUL2 persistence integration needs size recovery and re-audit.
Sotto/other modem execution, high-rate live serial, interrupt/DMA
contention, true RF TX/PTT state, and physical stack/wakeup behavior remain
untested here. None of standby hardware behavior, inbox persistence,
VFO inbox presentation, or LED arbitration was enabled. The default
firmware packs were not changed.

Evidence: `docs/evidence/k6-shared-api27-workload-20261128.json`.
