# API27 shared resident: virtual modem/USART1 stress and flash trade-offs

**28 November 2026. Experimental, offline-only. Do not flash these generated-copy
firmware images. No physical K6, USB serial device, SPI flash or RF was accessed.**

Starting from the C/Rust single-resident-owner firmware work at
`1d866019`, this pass covered two additional modem/serial workloads that
previously remained open, and measured candidate compile-time flash space.

## Actual Cortex-M0 module execution with virtual USART1 interrupts

The existing `tools/k6_shared_api27_module_scenarios.py` now supports six
explicit scenarios. All run through the real firmware KUL2 module loader,
module stack trampoline and module callbacks, not a mocked host API. Each
loads one level-compatible CRC-only module into a temporary **virtual**
KUL2 bank. The AFSK cases key/unkey the emulator's virtual radio only.

| Case | Return | Virtual workload | Observed main-stack SP margin |
|---|---:|---|---:|
| `host` | 42 | Scratch and LCD callbacks | 2,644 B |
| `kiss` | 0 | Single-byte binary KISS reply | 2,644 B |
| `api27` | 27 | Six C/Rust mailbox callbacks, RX ring and battery notice preservation | 2,644 B |
| `afsk` | 0 | Bell 202 eight-bit modulation + 64 queued UART RX bytes | 2,644 B |
| `serialstress` | 64 | Real USART1 handler consumes 64 ordered input bytes; checksum frame `C0 00 40 E0 07 C0` | 2,644 B |
| `afskburst` | 0 | Bell 202 128-bit modulation + 64 queued UART RX bytes | 2,644 B |

The AFSK modules required **exactly one** virtual TX-on and TX-off event,
no TX timeout, UART bytes drained, and a USART1 IRQ vector observed. The
longer burst exercised the synchronous low-power modem TX call over a longer
interval. The serial stress module used the normal KISS mode, checked all
64 bytes in order (sum = 0x07e0), returned to text diagnostics, and
exited without transmitting any RF.

For all six: **no CPU fault**, no observed SP entry into the static
resident allocation, and **3,796 bytes of module-stack space reported**
by the firmware on return. Continuous SP sampling on SRAM writes is used
because paint patterns can be restored during stack switching. The module
arena remains 11,776 bytes; the resident mailbox remains a single 976-byte
C object, not a second 708-byte Rust BSS allocation.

These results qualify the *tested virtual paths only*. The emulator's
USART1 ISR is a discrete service approximation, not physical, nested
interrupt timing. DMA, Sotto microphone sampling / RX decoder, actual
RF/PA turnaround, high-rate serial framing, physical SPI latency and
recovery after power glitches are **not** qualified. A real radio should
not run these experimental images.

Reproduce on a matching, previously compiled API27 copied firmware
image+ELF (both checked for exact equality before execution):

```sh
uv run --no-project --offline --with unicorn --with numpy \
  python3 tools/k6_shared_api27_module_scenarios.py IMAGE ELF \
  --scenarios host,kiss,api27,afsk,serialstress,afskburst
```

## Linked flash-space measurements

All images were built from a copied generated Aura tree with the same
C loader, API27 Rust/C shared owner, LTO, Rust `opt-level=z`,
`codegen-units=1`, core `blowfang-host,fd6818b,lean,spilib,txdog-quiet`
features and the same resident probe integrations. Only the named
`--cfg` gate changed. This is a comparison of experimental variants,
**not** an automatic pack selection or a change to default firmware.

| Profile | App image (limit 122,880 B) | Remaining flash | Reserved main stack | RAM0 free | Arena |
|---|---:|---:|---:|---:|---:|
| Full, Designer and raster boot | 122,016 B | **864 B** | 5,244 B | 356 B | 11,776 B |
| Raster boot off, Designer on | 122,052 B | **828 B** | 5,244 B | 356 B | 11,776 B |
| Designer off, raster boot on | 114,380 B | **8,500 B** | 5,620 B | 356 B | 11,776 B |

Turning raster boot **off** unexpectedly *increased* this link by 36
bytes, and offers no flash saving. Disabling Designer removed **7,636
bytes** from the resident binary (its exact effect is build-specific).
It **removes an existing user-facing feature**, so it is a capacity
comparison rather than a proposed silent production default.

For the Designer-off image, the copied generated K6CP cable capability
mask was corrected from 55 (Designer on) to 23 (Designer off). This
image passed a separate full-board boot/battery-notice check (one trusted
LOW BATTERY notice), C/Rust API27 audit, 64-byte KISS IRQ test, and
128-bit AFSK burst. Those module scenarios had an observed
**3,020-byte main-stack margin**. The actual virtual cable client also
read a **Designer-off, API27** capability response and uploaded/read
back a 252-byte module image exactly; sampled main-stack margin was
**3,324 bytes**. The Designer-off image is therefore an internally
consistent *emulator-only* profile.

There is no evidence for an equivalent multi-kilobyte saving *while
keeping all current native Designer behavior*. A possible follow-up is
splitting Designer's large display logic into an SPI loadable module or
optional UI page. That change must preserve editing, serial access and
the existing catalog pack and must be linked and emulator-tested before
claiming savings.

## Safety and testing

The existing fail-closed linked ELF gate still confirms a single
`K6_SHARED_RESIDENT`, six API27 callbacks, the 11,776-byte module arena,
positive RAM0 reservation and flash within the 122,880-byte limit.
The standard related regression suite finished with **146 passed,
23 skipped**. Optional Unicorn tests were run separately and passed;
the skips should not be interpreted as hardware success.

No firmware was installed on a physical radio, no user-owned SPI data
was altered, and no upstream GitHub push was performed. The alternative
Designer-off generated firmware was **not** installed or made the
default. Keep the physical standby, LED arbitration and VFO inbox
disabled until integration and hardware qualification are complete.

Evidence: `docs/evidence/k6-api27-modem-irq-flash-profile-20261128.json`.
