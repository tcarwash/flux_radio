# Flux sample acquisition: K6B, orange K6, UV-21
Research 2026-12-15, branch research/sample-acquisition-service-20261215. Offline findings, not a release or physical continuous receive qualification.

## Shared contract, different hardware

The portable sample_service and sample_capture API consumes indexed PCM16 or IQ16 blocks and tracks discontinuities. A new read-only, versioned policy in c/common/sample_targets.c and the opt-in K6 binding c/k6/sample_rx_target_bind.c verify board, observed chip, source, installed backend and target-specific qualification before MMIO access. These booleans must come from trusted host code, not a module.

| Board | Source and evidence | Current software status |
|---|---|---|
| K6 FD6818B | RF ID 0x4829; GP0 1-bit 17kHz IF physically routed to MCU PB1 | Prior RF experiments; full sample backend tested under mock peripherals / isolated Thumb; hardware vector lease and continuous acquisition pending |
| Orange K6 FD6818 | RF ID 0x4819; GP0 to PB1; prior physical original-FD6818 code-13 tone reception and DMA density tests | The same generic C pipeline and real register operations tested in a separate chip-pinned ARM emulation. Actual orange live DMA, ISR and RF state restore still unqualified |
| UV-21 v4 | BK4829 RF ID ALSO 0x4829, but MCU and pins differ. PA0 is mic/VOX input, PA1 battery, PB2 speaker amp enable. No verified MCU RX audio or IF pin | Host AIOC2 audio is working and verified. Native MCU PCM and K6 GP0 paths explicitly unavailable. The old read-only rxp probe supplies noncoherent NOT_AUDIO observations only |

Do not dispatch on RF ID alone: UV-21 and K6B share numeric 0x4829 yet are distinct boards. Explicit target admission blocks cross-device DMA. No actual target registration is published in production pack capabilities.

## Important K6 register correction

Compared research MMIO code with existing hardware-tested c/k6/mod/gp0dma.c and docs/k6-fd6818-audio.md. REG33 bit 8 = 1 disables GP0 output, so a typical idle REG33=0xD300 must be changed to 0xD200, preserving all other bits. REG34 low nibble selects GP0 IF code 13. The earlier prototype rejected 0xD300 and only wrote REG34; this pass corrected both errors. Save both values, enable GP0, select IF, verify, then restore REG34 before REG33. On failed write/readback, quarantine resources. K6B and orange tests now both use this start/stop sequence. Only simulated register traces were generated; no new physical RF test occurred.

## UV-21 USB audio reference

The archived AIOC2 48kHz signed 16-bit mono receive audio is resampled on the **host** to 8kHz and passed through the same C sample queue. tools/sample_host_af_replay.py accepts a named WAV and optional SHA256. It never touches serial, sound card or radio; no audio content is committed.

* 20s received NOAA voice: 960000 original frames, 160000 8kHz frames passed, zero gaps, perfect queue integrity, archived SHA256 1cc1e0cf0a57a76cd678d61f0e2148c81d9fd067ccb4b9f7479d2aa9080ef6f0.
* 12s quiet reference: 576000 original frames, 96000 8kHz frames passed, zero gaps, perfect integrity, SHA256 23e68cb630b2268393571c9ed29eb05b3170ada5225002fa5f81ff611655467c.

This is an off-radio acquisition provider for a companion Signal Lab/decoder. It does not imply an internal UV-21 sample service. Other Quansheng radios with the same BK4829 have an *additional analogue connection* from receiver AF to PA4 ADC (F4HWN AF Scope), but UV-21 pin census only confirms PA0 VOX, PA1 battery and PB2 amp. Do not copy the Quansheng PA4 assumption. Upstream research: https://github.com/armel/uv-k1-k5v3-firmware-custom/wiki/App-AF-Scope .

## Data-pack implementation priority and memory

tools/sample_service_budget.py now measures nine Cortex-M0 object files: 5520 bytes unlinked text; modeled dedicated buffer/state 2388 bytes. K6-specific backend including target bind sums to about 4142 bytes, which cannot be assumed to fit the historical approximately 4096-byte signed RAM module format even before PIC linking. A small Base discovery API plus optional Data acquisition engine, and possibly split service/modem modules, is preferred. The UV-21 needs its own U2M implementation and RAM budget; an offboard host service uses no UV-21 MCU RAM.

Reference headroom (not measured linked service): K6B Base+Data 18868 bytes; B full Base+Scan+Designer+Data 3520 bytes; B full IQ 768 bytes. Orange K6 RX-only four-pack 8368 bytes. UV-21 prior app 17388 bytes flash headroom but only about 2152 bytes static RAM free before stack. No direct cross-MCU flash-size comparison is valid.

## Next acceptance gates

1. B K6 receive-specific vector lease under the existing TXDOG owner, TIM17 Inbox arbitration, reserved DMA RAM, full PTT/retune/module-exit cleanup, real elapsed ISR cycle measurement.
2. Orange K6: independently qualify FD6818 register 33/34 acquisition/restore, DMA channel/timing and receiver state; preserve orange RX-only Data TX restrictions.
3. UV-21: identify a real on-MCU receiver AF/IF route using read-only board and known-signal evidence. Only enable native sampling if measured; use verified host AIOC path meantime.
4. Link actual pack images and authenticated module sizes, memory/stack checks and three-target emulator acceptance, then physical RX-only tests. Never advertise sample capability or flash the device on the basis of current offline results.

Original sources: docs/k6-fd6818-audio.md; c/k6/mod/gp0dma.c; docs/k6-sotto-gp0-dma-irq-20261125.md; orange parity docs/flux-three-target-parity-20261211.md; docs/flux-uv21-acquisition-evidence.md; UV21 reference radios/uv21/base/FACTS.md; docs/uv21-aioc2-physical-20261211.md.

## Data PIC core feasibility addendum

tests/c/sample_service_pic_probe.c includes the shared sample_service and sample_targets source in one K6M code blob with no writable globals, no RF writes or DMA. It identifies original/orange RFIC using the existing read-only API level 2, moves a four-frame block through the portable sample queue, reports that RX DMA is unavailable and returns without modifying radio state. The actual modem.k6mod.build loader compiled it with -fropi, linked at both 0 and 0x1000 and produced *identical* bytes: a 930-byte PIC module with entry offset 16. Native tests exercised both K6 chips and unknown-ID rejection. This is an offline build proof only, NOT a flashed module, complete acquisition backend, package ready to install or production Data pack capability. The full hardware implementation is too large for this short diagnostic and requires separate buffer and vector ownership.

## UV-21 U2M PIC compatibility addendum

tests/c/sample_uv21_pic_probe.c compiles the identical portable sample_service and sample_targets C core for the actual UV-21 U2M Cortex-M4 loader, distinct from the K6M build. Pinned UV-21 builder checked two-base-address position independence; resulting module is 1167 bytes with entry offset zero. The module exercises a four-frame synthetic sample queue inside the zeroed U2M-provided arena and reports SAMPLE ABI READY / USB AF HOST ONLY / MCU PCM NOT PROVEN. It refuses ABI mismatch, short RAM, nonexistent native RX sample source and any attempted K6 IF path. Two native/build tests pass, no RFIC writes, flash or serial access. This still does not create or prove a UV-21 MCU receive-audio source.
