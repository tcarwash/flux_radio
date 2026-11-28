# Radio Arcade: compiled virtual FSK / IQ loop (2026-11-28)

**Scope:** strictly offline simulator. Neither an installed modem nor the real
Quansheng K6 was accessed or transmitted from. This runs compiled Cortex-M0
*test fixtures* for both finite native-FSK transmit and receive, connected
through the simulated 2-FSK IQ air in `sim/k6emu/rf/virtual_link.py`.

## Validated path

```text
Python NimPeer.move() -> 35-byte FA/v1 turn frame -> append 0x00 for even FIFO
  -> Cortex-M0 virtual TX fixture (native FSK FIFO, 4800 baud, finite burst)
  -> virtual RF channel (offset, timing drift, sampled IQ + C/N noise)
  -> Cortex-M0 virtual RX fixture (independent sample/FSK demodulator)
  -> require exact 36-byte frame and 0x00 padding -> CRC16, directed frame
  -> NimPeer.receive() -> ACK frame -> reverse the same TX/IQ/RX pipeline
```

The driver, `tools/k6_arcade_virtual_rf.py`, sends one packet per
**non-overlapping half-duplex virtual slot**. It never feeds transmitted bytes
to the receiving game, and rejects ambiguous, malformed, CRC-invalid or
incorrectly padded recovered packets. Session/destination, turn/state-tag,
replay handling and ACK semantics are checked by the existing `NimPeer` game.

A full five-turn virtual game succeeds with a correct winner and ten physical-
model packet transmissions (one MOVE and ACK per turn). Tests also deliberately:

- erase a packet or ACK at the virtual receive boundary; retries reuse the
  **identical outstanding move** and duplicate moves are ACKed once more,
  without advancing the game twice;
- invert one transmitted FSK payload symbol *before the IQ is sampled*; the
  receiver can acquire the damaged packet, but its game CRC rejects it;
- detune the receiver or impose 15,000 ppm symbol-clock error; neither should
  hallucinate a valid game packet;
- exhaust a bounded 1–8 attempt budget and refuse to advance to the next turn.

Run:

```sh
python3 tools/k6_arcade_virtual_rf.py
python3 tools/k6_arcade_virtual_rf.py --drop-first-ack --corrupt-first-move
python3 -m pytest -q tests/test_k6_arcade_virtual_rf.py
```

The CLI returns machine-readable JSON including a per-transmission receipt,
CRC validity, RX overrun/underflow counts and **virtual** time; it does not
open a serial device, SDR, PTT or radio control port. In a Python environment
with a third-party `tools` package installed, the standalone CLI prioritizes
this repository's `tools` folder. The test similarly pins that namespace.

## Small virtual impairment sweep (30 trials)

Measurement: 35-byte payload, one 36-byte FSK burst per trial, 240 kS/s,
1,800 Hz deviation, two deterministic noise seeds, offsets of 0, +1,000,
+2,500 Hz, 25 kHz reference C/N. Source result:
`docs/data/k6-arcade-virtual-rf-sweep-20261128.json`.

| Virtual C/N | CRC-valid and byte-exact packets | Interpretation |
|---|---:|---|
| 25 dB | 6 / 6 | All succeeded at the sampled offsets and seeds |
| 12 dB | 2 / 6 | Some packets acquired but failed CRC |
| 6 dB | 0 / 6 | No complete valid frame in the sampled cases |
| 0 dB | 0 / 6 | No complete valid frame in the sampled cases |
| −6 dB | 0 / 6 | No complete valid frame in the sampled cases |

The small number of trials is **not** a BER curve, packet sensitivity
specification or empirical B-chip RF measurement. These numbers depend on
this simulator's front-end, acquisition and artificial noise model, which
is not fully calibrated to physical radio measurements. Reproducible raw
rows include per-trial acquisition/CRC status for later regression comparisons.

## Important blockers before two real radios play

1. There is no qualified bidirectional arbitrary-packet mode on a physical
   FD6818B/K6 at present. The existing Flux TNC has bounded APRS transmit,
   but not the proven RX counterpart for an arbitrary Nim payload. The API27
   loopback provider is in-RAM test scaffolding, **not RF**. Sotto voice does
   not provide this packet transport. Do not advertise a real 2-radio mode.
2. The radio's `arcade_nim.c` remains a **local hot-seat game**. An independent
   Cortex-M0-compatible C turn-state machine now passes Python exact-byte
   parity tests and a two-C-endpoint virtual IQ game; see
   `docs/k6-radio-arcade-nim-c-state-20261128.md`. However the module UI
   still has no packet send/receive path, and a host-owned provider lease
   has not been implemented or qualified.
3. No complete overlapping-burst collision/CSMA simulation is included.
   Serialized packet slots demonstrate half-duplex *application exchange*,
   but cannot validate busy-channel deferral, symbol overlap, modem coexistence,
   antenna switching or link-layer retries under interference.
4. There is no identity authentication, pairing, RF authorization, or
   unattended-key safety enforcement in the turn protocol. Callsign labels
   and CRC tags are consistency checks, **not proof of sender identity**.
5. Required future milestones: installed-provider discovery with explicit
   capability + bounded MTU; safe provider-owned RX/TX callbacks (not direct
   register FSK); an integrated game UI with host-owned modem handoff;
   two **complete module endpoints** and half-duplex collision/RF-ownership
   testing; then attended, authorized dummy-load hardware tests.

Do not use this Python model as evidence that a K6 can currently send or
receive these messages via RF. The `docs/k6-radio-arcade-transport-20261128.md`
protocol definition remains authoritative for the 35-byte game frame.
