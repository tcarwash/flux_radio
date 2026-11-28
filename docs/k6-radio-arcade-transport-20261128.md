# Radio Arcade: portable turn packets and virtual game, v1

2026-11-28 implementation checkpoint. **No radio module, modem integration or
physical over-the-air game has been built or verified.** This is a small
transport-independent protocol and a deterministic two-peer simulation to
prevent recreating the original Groundwave direct-register RF path.

## 2026-11-28: compiled virtual FSK channel

The 35-byte frame now traverses an independent compiled Cortex-M0 finite-FSK
transmitter, sampled noisy virtual IQ, and compiled Cortex-M0 FSK receiver.
A whole five-turn game with ACKs succeeds. Lost ACK, damaged RF symbol,
retune mismatch, drift, and bounded retries have dedicated tests. This is
**simulator evidence only**, not a physical K6 or installed modem. Details
and a 30-trial C/N/frequency-offset sweep are recorded in
`docs/k6-radio-arcade-virtual-fsk-20261128.md`.

## 2026-11-28: C turn-state parity

Added `c/k6/mod/k6_arcade_nim_state.h`: the complete bounded turn state
machine mirrors Python `NimPeer` byte-for-byte, including CRC32 state tags,
duplicate suppression, ACKs, move ordering and session checks. Native host
unit tests and Cortex-M0 object compilation pass. A game between **two C
application endpoints** through compiled M0 FSK TX, virtual IQ and compiled
M0 FSK RX also passes with packet corruption and a lost ACK. Details:
`docs/k6-radio-arcade-nim-c-state-20261128.md`. No installed radio module
uses this transport yet; the existing `arcade_nim.c` still does local play.

## What works now

- `tools/k6_radio_arcade.py`: pure-Python game/session reference with fixed
  **35-byte** frames, CRC-16/CCITT-FALSE, typed IDs, session and turn numbers,
  state consistency tags, ACKs and byte-identical retransmission. `NimPeer`
  implements a 12-stone, alternating-player game: take 1–3 stones; the player
  taking the last wins. Rejects off-turn, stale, wrong-destination and
  inconsistent-state messages; duplicate moves are ACKed without replay.
  A subsequent valid opponent move implicitly confirms an earlier local move
  when its ACK was lost.
- `c/k6/mod/k6_arcade_wire.h`: **Cortex-M0-compatible** envelope encode/decode
  helpers without any radio API, RAM arena allocation, native modem access,
  packet emission, or libc calls. The header and Python serializer agree on
  golden vectors byte-for-byte in the host C tests.
- `tools/k6_radio_arcade_demo.py`: two virtual stations exchange five moves,
  deliberately lose an ACK, and arrive at the same winner without RF.
- `choose_packet_provider()` rejects voice-only services, TX-only modules,
  RX-only modules, unverified packet modes and providers with an insufficient
  payload MTU. It returns metadata only, **not authority to transmit**.

### Canonical on-wire bytes (v1, 35 bytes)

| Offset | Bytes | Encoding |
|---|---:|---|
| 0 | 2 | ASCII `FA` magic |
| 2 | 1 | Protocol version `1` |
| 3 | 1 | Game ID (`1` = Nim fixture) |
| 4 | 1 | Kind (`1` = MOVE, `2` = ACK) |
| 5 | 1 | Reserved flags, must be zero |
| 6 | 4 | Nonzero session ID (little endian) |
| 10 | 2 | Nonzero turn number (little endian) |
| 12 | 8 | Sender station ID, uppercase ASCII, NUL padded |
| 20 | 8 | Intended recipient, same encoding |
| 28 | 4 | CRC32 state tag (little endian) |
| 32 | 1 | Nim stones taken (`1`–`3`) |
| 33 | 2 | CRC-16/CCITT-FALSE of bytes `0–32` (little endian) |

The **MOVE** tag is the state *before* the action and **ACK** tag is the state
*after* it. State CRC32 includes the session, ordered participants, starting
station, turn, remaining stones, and next player/winner; it detects accidental
state disagreement. **CRC32 and CRC16 are not cryptographic authentication**:
an on-air integration must not treat callsign labels or CRCs as proof of the
sender's identity. The game must never blindly retransmit untrusted content
or take user actions from unauthenticated packets.

### Existing radio limitations

- Groundwave's Flux build (`gw_flux.c`) currently supports local play only:
  the historic `gw.c` FFSK TX/receiver registers target the old FD6818 and
  must not be re-enabled on the B chip. The old 64-byte Groundwave wire
  protocol is **not** this v1 arcade frame. A Groundwave transport port
  requires an explicit payload adapter and separate compatibility choice.
- The currently integrated Flux TNC has bounded APRS-1200 packet TX, but not
  the corresponding qualified arbitrary-packet RX path; that is **not** an
  eligible bidirectional service. Sotto voice is not a packet carrier.
- The native FSK TX FIFO work and packet provider registry do not yet prove
  live bidirectional FSK framing. No new custom RF protocol should key TX
  until a reviewed managed host path has RX, TX, max-frame and error reporting
  capabilities and passes a separate authorized radio qualification.

### Next integration milestones (open)

1. **Implemented in M0 emulator:** `c/k6/mod/arcade_nim.c` is a 1,901-byte
   hot-seat Nim module (K6 API6) that uses the standard 6-line LCD and shared
   keypad scanner. `1/2/3` or UP/DOWN select, MENU commits, MENU after a win
   restarts, and EXIT returns to Aura. The 5 targeted M0 tests cover the
   entire game, illegal moves, restart, screen text and zero TX commands.
   It is **not yet physically installed or validated** on a K6. Its locally
   generated Catalog package has a distinct `arcade-nim` slug and stays
   experimental, with no RF multiplayer claim.
2. **Completed independently (not yet linked to a game module):** bounded C
   Nim application state, Python/C CRC32 parity, in-place 35-byte reply
   buffer sharing, and two-C-endpoint virtual FSK/IQ exchange. See
   `docs/k6-radio-arcade-nim-c-state-20261128.md`.
3. Design host-owned bidirectional packet services (possibly via a future
   Data-pack FSK provider, or a separately qualified installed modem). The
   host owns a single foreground module and must not launch nested modules.
   Expose RX/TX capability and MTU without rewriting the evolving base ABI.
4. Attach this protocol to that service through an explicit user-controlled,
   half-duplex turn-send operation. Include station identity, no automatic TX,
   acknowledgement timeouts/backoff and a safe cancel/exit path.
5. **Partially complete:** compiled Cortex-M0 virtual TX -> sampled IQ ->
   compiled Cortex-M0 RX carries correct Nim turns, with simulated symbol
   corruption, lost ACK and retry. **Still open:** collisions, half-duplex
   RF ownership and combined two-M0 game/packet modules. See
   `docs/k6-radio-arcade-virtual-fsk-20261128.md`.
6. An attended dummy-load bench qualification must use a freshly authorized
   bounded TX workflow, verify TX off after every turn and validate
   counterpart packet reception. Do not claim RF compatibility from Python
   or a native C header compile.

Run `python3 tools/k6_radio_arcade_demo.py` for a no-hardware walkthrough and
`python3 -m pytest -q tests/test_k6_radio_arcade.py` for the fixture tests.
