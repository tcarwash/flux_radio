# Resident Scan source recovery — 2026-12-09

The K6 restoration must use the later resident Scan architecture from
`research/scan-dsp-20261207`, not attempt to squeeze the stale standalone
SURF module into the live firmware's protected scratch area. See
`flux-k6-surf-runtime-budget-20261209.md` for the physical failure.

## Recovered source

Three-way merge of the resident SURF engine with the integration branch's
single shared lens, peak, sampling and receive-HAL implementation. The
resident mode (`K6_SCAN_DSP_HOST`) restores completed-sweep waterfall,
frequency-coordinate invalidation, accelerated held navigation, quiet
VFO-B handoff, remote-key callback and close-in IQ hook. It retains the
immediate A/B response, pulsed confirmation and paused-caret fixes from
`258680f6`, including the no-double-cycle fallback. The existing small
launcher (`surf_scan.c`), FFT/snapshot/scan C units and fixed-point linear
power averaging are brought forward from the research branch. The IQ
callback now shares the exact peak struct type rather than casting an
independently declared struct. IQ-return keys are dispatched before the
next sweep, and a negative IQ return shows an unavailable note.

The standalone build keeps its prior state layout, key behavior and
binary: 9,620-byte SURF FIX, SHA-256
`837a26d514837cafd3c2af563d133499d96ad628a3f330edf9f201a31540fcd5`.
The historical slot-27 trial remains blocked by its runtime budget. The
resident-only enhancements are gated in the same source to avoid making
legacy API16 and original-chip targets require unavailable services.

The API34 C header restores the exact append-only slots 25–34 from the
reference. ARM offsetof checks pin the old API24 prefix and each relevant
new offset through scan_key=316; normal default KM_LEVEL remains 23.
Declaration is not proof of implementation: ordinary builds do not
advertise the new services merely because the header contains them.

## Modeled resident budget

| Item | Bytes |
|---|---:|
| Arena | 11,776 |
| API34 PIC launcher code | 3,492 |
| Image header/tag | 24 |
| Protected LCD callback stack | 1,040 |
| Scratch available | 7,220 |
| Resident prefix (1,844-byte state + 1,024-byte 128-peak table + 12 padding) | 2,880 |
| IQ snapshot / FFT frame | 2,692 |
| IQ UI state | 1,304 |
| Remaining scratch | 344 |

ARM compile-time assertions verify the actual layout. Resident entry
now rejects a scratch area smaller than its complete 2,880-byte prefix
before RF operations, not just if its base state fails to fit. Full IQ
workspace is separately checked by the launcher. The table is a modeled
budget for the previously observed arena/reservation, not a newly linked
firmware or measurement of physical stack high water.

## Tests and blockers

47 trial/shared-policy/navigation tests, eight resident-mode tests and
four additional power-average/scanner build/ABI tests passed. The resident
Cortex-M0 harness runs the actual merged C source with scratch sized for
the API34 launcher, but uses modeled receiver and physical keypad and
no IQ callback. It checks the four historical regression cases, waterfall
toggle and tuning, RF register restoration and insufficient scratch
rejection. The actual launcher is PIC-linked and rejects an API25 host.
The IF C source units also compile for Cortex-M0. These are NOT claims of
real DMA/ADC performance, remote key operation or actual firmware linking.

Remaining: recover newer Rust live/Scan ABI dispatch and guarded
module-UI overlay, include the resident objects in the opt-in firmware
build, choose the launcher only for a verified compatible pack/catalog,
measure complete linked flash/RAM and preserve >=512 B release headroom.
Retain old/experimental optional ABI restrictions; do not enable
unavailable APIs or change original FD6818 RX-only policy. Restore and
run historical RF replay fixtures separately; the underlying GP0 receive
quality remains a research blocker. No radio accessed or changed in this
source recovery. The UV-21 gate remains locked.
