# K6 B-chip SURF runtime budget: physical finding, 2026-12-09

This supersedes the interpretation of the five LCD frames in the earlier
physical trial entry of `flux-k6-first-restoration.md`. Those were standby
VFO frames; queued remote RUN and virtual-key acknowledgments did not prove
SURF was running. No positive SURF execution/interaction claim is justified.

A subsequent read-only inventory and one receive-only RUN using the known
working research host CLI verified the exact build `773cac6cbea9e419`, slot
27 label SURF FIX and the full installed 9,644-byte image SHA-256
`6a71ce9f2f5bae7705ce470e1fecb4d997a6e43f3c602dcbf55f97a83c4f3eeb`.
Without interleaved screenshot or keypad requests, the framed completion was:

```json
{"slot":27,"load":9620,"returned":true,"result":-4,"reports":[]}
```

Pre/post status: idle standby, TX off, VFOs 146.560/446.000 MHz unchanged.
No new module install, core flash or TX was performed. Orange K6 untouched.

## Cause and reproduction

The reference generated pager's `scratch_end()` reserves 1,040 B for the
isolated LCD callback stack in this configuration. The 11,776 B arena,
9,644 B aligned K6M image and that reservation leave 1,092 B. ARM Clang
record layout confirms `sizeof(sf_t) == 1500`, `sizeof(pm_t) == 8`.
The module returns -4 before touching the receiver or drawing. The old
emulator's unreserved scratch model was overly generous by 1,040 B.

The trial tool now compiles static assertions for the state sizes and
models aligned image overhead, reserved stack, state and peak capacity.
It rejects the invalid trial before serial I/O and rejects unmodeled live
builds. A new Cortex-M0 test runs the same compiled code with the actual
scratch constraint and reproduces -4 with no LCD frames or RF writes.
A one-peak budget is merely the minimum functional admission check, not
full parity; 128 retained peaks would require 8,188 B or less standalone
code at the current state size. The dry run explicitly reports BLOCKED.

## Recovery direction

Slot 0's preserved original is an API-34, 3,156 B code / 3,180 B K6M
module. It uses the resident Scan engine (`scan_surf`), with `scan_key`
for remote input, rather than the integration branch's older monolithic
API-16 module. The working source reference is
`research/scan-dsp-20261207`, especially `c/k6/mod/surf_scan.c`, its
resident wide scanner and the API-34 remote UI support. Both the older
standalone path and the newer resident engine must retain shared lens,
peak and sampling policy; do not remove the host stack reservation or
silently reduce retained peaks to make the stale module appear to fit.

Measured compiler no-inline experiments reached 9,528 B from 9,620 B,
still insufficient for even the state. No experimental compiler flags
or source size tricks were committed. No need to install another copy
of this older module. Restore the resident Scan architecture and API
alongside the newer live host capabilities, then validate candidate-linked
RAM/flash budgets, module lifecycle, controls and real RF independently.
A module RUN completion with matching slot and successful return must be
required before screenshots can count toward physical acceptance.
