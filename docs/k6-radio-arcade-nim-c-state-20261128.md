# Cortex-M0 Radio Arcade Nim state machine (2026-11-28)

This checkpoint implements the **application half** of the Radio Arcade Nim
turn protocol in portable C. It introduces **no radio features, no new host
API callbacks, and no transmitter or receiver operations**. It is suitable for
later use by a loadable K6 module only after a separate, qualified managed
packet transport exists.

## Implementation

`c/k6/mod/k6_arcade_nim_state.h` is a pure C, allocation-free state machine
using the existing 35-byte `k6_arcade_wire.h` packet codec. It intentionally
contains **no libc, floating point, dynamic storage, persistent globals,
GPIO/SPI/UART/FD6818 register access, PTT, or firmware API dependency**. It
compiles for Thumbv6-M / Cortex-M0 with `-Oz -fropi`.

It implements:

- canonical, directed station IDs and nonzero session matching;
- CRC32/IEEE state-consistency tag **byte-for-byte identical** to Python's
  `NimPeer._tag()` for the starting station, opposite station, remaining
  stones, move counter and next player/winner;
- turn validity and bounded take-1-to-3-stones rules, with terminal winner;
- one outstanding MOVE, retry by replaying the identical stored 35-byte
  packet, and exact duplicate MOVE -> cached ACK without game-state change;
- correct ACK state validation and implicit acknowledgement when a valid
  subsequent remote move arrives even if the prior ACK was lost;
- fail-closed handling of conflicting moves, invalid CRCs, wrong sessions,
  unexpected destinations, malformed callsigns and turn-number overflow;
- in-place received-MOVE-to-ACK conversion with the **same 35-byte buffer**:
  the accepted wire is saved before the ACK overwrites caller scratch. This
  supports small module RAM budgets without allocating a second I/O buffer.

Return conventions: `k6_an_move` is 0 on success or -1 on refusal;
`k6_an_receive` returns 1 for an accepted/duplicate MOVE with a generated
ACK, 0 for an accepted/ignored ACK with no output, or -1 for a rejected input.
It **never transmits an output packet**. The future UI/transport layer must
decide whether and when to send the returned ACK over an authorized modem.

## Evidence

`tests/test_k6_arcade_nim_c_state.py` compiles a native C wrapper and directly
compares its bytes and state after each step with `NimPeer` from
`tools/k6_radio_arcade.py` across multiple session IDs and both starters.
The suite covers complete games, duplicate/reordered/invalid packet handling,
no unacknowledged move progression, implicit ACK, overflow, buffer sharing,
and a direct Cortex-M0 object compile.

The most important final test connects **two copies of this C game-state
machine** through the existing compiled Cortex-M0 FSK TX fixture, simulated
IQ channel, and compiled Cortex-M0 FSK RX fixture. A complete five-turn game
passes with both a lost ACK and a symbol-corrupted MOVE, with retransmission
but no double-applied moves. Only bytes recovered from IQ reach the C receive
function; RF activity remains entirely virtual.

## Remaining integration blockers

- `c/k6/mod/arcade_nim.c` is still a tested **local hot-seat** module and has
  not yet been refactored to drive `k6_an_t` in an RF multiplayer UI. Keeping
  that local playable option isolated preserves its small ~1.9 KiB size.
- The physical K6 has no **qualified bidirectional** arbitrary-packet modem
  provider. Existing API27 provider mailbox uses sequential host-owned
  operations but is not a validated physical packet RX/TX link; the existing
  TNC's APRS transmit is not enough for arbitrary arcade messages.
- No RF channel authorization, collision/CSMA behavior, half-duplex hardware
  switching, pairing or cryptographic identity verification is implemented.
  Callsigns and CRCs provide consistency, **not authentication**.
- Next: design a versioned host-owned receive/send interface and a game UI
  bound to the C state machine, independently qualify the provider under
  combined virtual RF, then perform attended dummy-load tests with PTT-off
  guarantees. No firmware flash was attempted in this checkpoint.
