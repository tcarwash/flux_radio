# FM from Flux IQ, and on-radio memory groups — design checkpoint

2026-11-28. The user selected **FM first** for Radio Control IQ decoding and
confirmed **on-radio** integration for memory categories. This change adds two
non-invasive reference implementations, **not** a production radio capability.

## Experimental offline NFM demodulator

`tools/k6_iq_fm_decode.py` reads a successful, verified capture pair produced
by `tools/k6_iq_capture.py`: a `.npz` containing signed interleaved I/Q and
per-frame sequence/index/time metadata, plus a matching `.json` capture report.
It rejects missing/overloaded samples, invalid CRC/continuity result flags,
frame index/time discontinuities, inconsistent metadata, implausible rates,
and oversized/unknown archive contents. It **never** opens `/dev/ttyUSB0` or
keys the transmitter.

It computes the phase-difference FM discriminator, subtracts the median IF
carrier offset, uses an audio low-pass and optional **75-µs de-emphasis**, and
resamples to mono 8-kHz signed PCM16 WAV. The default **2.5-kHz deviation** is
an audio scaling reference, **not** a claimed RF-deviation measurement. The
measured average sample rate is used, not an invented fixed GP0 ADC clock.
The resulting WAV and JSON go only to explicitly selected new local files;
no capture is uploaded to the Catalog or checked into Git. Output is flagged
`qualified_audio=false` even when all input continuity checks pass.

Offline example, on a previously validated local capture (new output only):

```sh
python3 tools/k6_iq_fm_decode.py /path/to/iq.npz \
  --report /path/to/iq.json --output /tmp/flux-iq-fm-monitor.wav
```

**Limitations:** the current IQ frontend is GP0-derived, quantized, mixed,
subject to unknown IF alias/rejection, and has a variable-rate physical path.
The reference assumes the capture's measured *mean* sample rate, so actual
sample-clock jitter and oscillator offset may degrade tone fidelity. A captured
FM channel has ordinary analog noise when unsquelched; digital-style silence
is not expected. No calibration or real captured FM intelligibility has been
established by these unit tests. De-emphasis, deemphasis source, NFM ±2.5 kHz,
and any subsequent noise/squelch heuristics require signal-generator bench
qualification before playback is integrated into Radio Control.

The future **optional Radio Control IQ** workflow must claim the cable
exclusively; disable periodic LCD polling and coordinate with rigctld,
module installation and recovery. Do not auto-stop an existing Hamlib bridge.
Treat successful serial capture, decoded audio and RF-quality validation as
three separate outcomes.

## Separate SPI category metadata, not a channel-record migration

The portable simulator/reference module
`sim/k6emu/memory_groups.py` implements an **experimental, not installed**
version 1 object (`K6CG`) with magic/version, body CRC32, up to 32 ASCII group
names, and up to 1000 sparse slot records. Each membership records
`slot_id`, `group_id` and **CRC32 of the exact 32-byte channel record**.
A mismatch or empty slot suppresses the stale membership without touching
or restoring the channel. Invalid/duplicate/unknown records reject the
metadata object, and native firmware should safely fall back to All memories.

Each channel may belong to **one named group** initially. Uncategorized
channels remain in All. A group filter can constrain memory-mode browsing
and optionally scan candidates; native scan dwell/squelch/timing and TX policy
remain owned by firmware. A metadata object never grants transmission
permission, changes receiver frequency by itself, or changes the original
radio memory bytes. The simulator proves navigation and stale-slot behavior,
**not** actual firmware integration or reflash safety.

The current worst-case reference object fits within one 16 KiB KUL2 logical
object; actual KUL2 capacity and packing require a separate size audit. Do
not guess an unused object ID: reserve one only after inspecting collisions
with modules, themes, system pages and future typed objects. Use verified
copy-on-write installation and a rollback-safe boot reader. Channel bank
and KUL2 storage layouts stay unchanged; an optional extra typed object can
be ignored by older firmware. A final firmware ABI and compatibility policy
must be versioned and tested before shipping.

Next gates: real RF FM test tones through capture and offline playback;
then exclusive-session UI orchestration, live capability check, native SPI
metadata reader and category selector, combined-size regression, simulator
boot/failure tests, and attended hardware validation. Both parent tasks
remain open in `plan.md`.
