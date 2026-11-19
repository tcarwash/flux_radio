# Upstream digital-mode review, 2026-11-19

Reviewed freshly fetched `baitisj/blowfang` main at `ef67e4cfcec9778c8bc4f26509869f9cb482d73a`
and `baitisj/sotto` main at `a10dc27a11e618bf839d96830885f458b57fdb58`, plus open
blowfang PRs #211–213. This was read-only source review; the occupied radio was not
opened, flashed or used. Nothing was merged into Flux and no codec pin was changed.

Both the reviewed blowfang main and Flux's existing codec checkout use sotto
`7715cecc0e6b3f2fbacdd17260026e12a952037a` (November 10), 34 commits behind the
reviewed sotto main. Reviewing only the pinned submodule misses newer codec work.

## Significant findings

| Area | Current upstream evidence | Relevance to Flux |
|---|---|---|
| K6 C4FM transmission | On-radio FSK signs plus timed deviation-gain writes; YSF callsigns recognized by an FTM-300DR; complete stored Sotto clip recovered by the Pluto | Strong firmware-only modem lead; investigate the B-chip implementation rather than require PCM analog injection |
| FuSotto reception | `ysfrx` on main reconstructs compressed voice frames byte-exact in six reported bench calls | Reuse decoder, timing and packet-handling work; main's receiver does not yet play audio |
| Playback extension | Open PR #213 adds `sotto_play`, callsign display and return-to-listening | Design/reference, not a merged or independently verified feature; handle Flux ABI conflicts explicitly |
| DSotto raw | Portable framing and coding for a raw 4FSK PHY, with UV-380-specific C6000 integration | Portable framing can be useful; the hardware implementation is not a K6 driver |
| Codec changes | Lower-delay configuration, substantial M4 optimizations, newer v3.8 quality improvement, browser encoder | Strengthens PC-side encoding and warrants a fresh M0 budget; does not establish K6 encoding support |

### C4FM transmission: real advance, bounded evidence

[docs/k6-c4fm.md](https://github.com/baitisj/blowfang/blob/ef67e4cfcec9778c8bc4f26509869f9cb482d73a/docs/k6-c4fm.md)
reports live gain changes producing four deviations at 4800 symbols/s. FIFO-derived
clock synchronization fixes MCU/chip drift, and packet chaining extends calls.
The FTM displayed AG7EW; a stored Sotto 400 clip's 240 bytes were recovered completely
by a software receiver. DMR-shaped data also has bench results, but stock DMR
interoperability and arbitrary PCM modulation are not established by those tests.

Candidate code: `c4probe.c`, `c4fifo.c`, `c4lock.c`, `c4sotto.c`, `c4voice.c`,
`modem/k6c4fm.py`. The c4voice repository asset is AMBE silence, not an included
AMBE encoder. Recognizing a YSF callsign does not imply a stock radio decodes
Sotto audio. Sotto requires its own compatible voice decoder.

### Receive and playback: keep the stages distinct

[Merged PR #207](https://github.com/baitisj/blowfang/pull/207) reports all six test
calls reconstructed byte-exact. Fixes include avoiding key polling within a call,
associating payload with its own frame header, and following CPU-dependent DMA
rate over approximately 0.7 ms. This timing work is directly relevant to Flux's
GP0 observations, whose rate also varies with workload.

[Open PR #213](https://github.com/baitisj/blowfang/pull/213) adds a playback handoff
after the receiver module returns, caller identification, replay and automatic
listener reload. Its description reports software/emulator tests and queued
hardware checks. This is receive-then-play, not proof of simultaneous continuous
RF demodulation and voice synthesis.

Flux's append-only module ABI is already at level 23; upstream's new level 11
fields must be adapted into a fresh compatible extension. Copying its numeric
level/layout would collide with existing Flux services. Its bootloader-RAM proposal
also needs validation against this board, bootloader and lifetime rules.

### Sotto encoding: earlier figures need qualification

[Latest c-port analysis](https://github.com/baitisj/sotto/blob/a10dc27a11e618bf839d96830885f458b57fdb58/docs/c-port.md)
reports the 8 kHz Sotto 1200 encoder at about 69–70 MHz worst modeled Cortex-M4
cost, versus about 113–115 previously. State falls from 37,520 to 24,400 bytes,
plus roughly 5 KB GCC stack. Several speedups use M4 DSP instructions or Thumb-2
assembly; their cycle figures cannot be assigned to the K6's M0.

The old K6 survey still prints roughly 10x CPU and 34 KB state, but is not a fresh
benchmark of current code. There is no reviewed evidence of current real-time
encoding on the K6. Default encoder state and stack still exceed its total RAM
budget; lower-delay builds may change that budget and need direct M0 measurement.

[PR #188](https://github.com/baitisj/sotto/pull/188) improves v3.8 quality through
peak-weighted shape selection without changing its frame format or decoder. It is
not a smaller codec, and the lower-rate encoders are unchanged by that selection.
[Lower-delay options](https://github.com/baitisj/sotto/blob/a10dc27a11e618bf839d96830885f458b57fdb58/docs/sotto-1200.md)
include shorter pitch tracking and reduced look-ahead, with measured quality tradeoffs.

[Progressive delivery PR #182](https://github.com/baitisj/sotto/pull/182) proposes
progressive and block-progressive delivery of existing voice frames; its original
scope excludes radio receiver/C fill-layer implementation. Do not treat the Python
reference and simulation gains as a delivered K6 feature.

### DSotto raw: hardware distinction matters

[Merged PR #209](https://github.com/baitisj/blowfang/pull/209) introduces DSR120,
120 ms frames with a rate-1/6 code, on the UV-380 C6000's raw 4800-symbol/s PHY.
[Open PR #212](https://github.com/baitisj/blowfang/pull/212) reports 45/45 transmitted
voice superframes recovered by the Pluto, with no bad CRC. Portable `c/common/dsr_tx`
and `modem/dsr.py` are candidate shared components; the C6000 transport is not
present in the Baofeng K6.

APRS PR #210/#211 also address learned-clock poisoning and per-packet frequency
offset, relevant to the user's APRS decoder work; they are separate from voice
encoding and PCM transport.

## Implication for the sound-card helper

The most practical design still exposes PCM to applications while encoding voice
on the PC and sending compressed frames over serial. Upstream's newer modem and
frame code provide substantially better starting points for the RF side than an
entirely new PCM-to-modulator route. A compatible receiver can return compressed
voice frames for PC playback; arbitrary modem audio remains a different mode.

Suggested integration order, without radio access:

1. Build isolated upstream codec/portable-framer host tests and interoperability
   vectors, pinned to the reviewed revisions; keep Flux's existing build unchanged.
2. Review native TX sign/deviation scheduling for the FD6818B, including register
   mapping, FIFO behavior and timing. Upstream's results are not a B-chip validation.
3. Define a serial compressed-voice stream with buffering, flow control, finite
   key-up, disconnect handling and frame counters. Keep it independent of the
   virtual audio backend so PipeWire/PulseAudio, Windows and macOS can share it.
4. Adapt FuSotto framing/decoding and the playback handoff, preserving Flux's ABI.
5. Separately re-run the current fixed encoder on the M0 model, with default and
   lower-delay configurations; report state, stack, flash and worst-frame cycles.
   Do not promise on-radio encoding based on M4 results.
6. When the radio is free, validate the B-chip modem and measured RF/timing behavior.

This review changes the modem starting point considerably. It does not establish
an accessible native PCM/IQ transmit port or a working on-radio Sotto encoder.
