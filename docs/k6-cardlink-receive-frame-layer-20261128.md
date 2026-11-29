# CardLink RX: bounded frame decoder and PXK6 record reassembly

**Checkpoint:** November 28, 2026. Offline parser / demodulation boundary,
not physical RF reception. No K6 or RTL-SDR hardware was opened or used.

## What was implemented

`tools/k6_cardlink_rx.py` reads a sequence of **already-demodulated
16-byte CardLink frames** and performs:

- CRC-16/CCITT-FALSE validation against the real FD6818B C source
  `c/k6/card_air.c`.
- Detection of valid frames in unaligned/noisy byte streams, including
  the two supported FD6818B FIFO *word-byte orientations*.
- Source-independent, read-only BEGIN/DATA/END reassembly with
  exact transfer ID and monotonically increasing sequence numbers,
  denial of out-of-order frames, duplicate DATA checking, strict
  zero-padding on the final data frame and replay de-duplication.
- One in-progress card of at most **2,800 bytes**, plus at most
  **32 completed cards**, and input limited to 16 MiB.
- Card length/version/CRC32 in the BEGIN and END metadata. The complete
  bytes must also pass the PXK6 record parser's width/height,
  palette-depth, callsign/grid, payload, raster-index/padding,
  optional animation and *inner* record CRC32 checks.
- No host RF control, auto ACK, modem TX, serial, KUL2, SPI or
  other radio actions. Reading frames never emits anything on air.

**Frame layout**, identical to `k6_card_air_encode`:

| Byte offset | Field |
|---|---|
| 0 | `0xD6` magic |
| 1 | Kind: BEGIN=1, DATA=2, END=3, ACK=4, NAK=5 |
| 2–3 | Transfer ID, LE16 |
| 4–5 | Sequence number, LE16 |
| 6–13 | 8-byte payload |
| 14–15 | CCITT-FALSE CRC16, LE16 over bytes 0–13 |

BEGIN and END metadata contain a LE16 full record size,
LE32 record CRC32, version 1 and zero reserved byte. DATA frames
carry 8 bytes and pad only the last frame with zeros. The actual
radio module uses stop-and-wait ACK/NAK; this offline decoder is
passive and never participates in acknowledgements.

## CLI and limits

```bash
python3 tools/k6_cardlink_rx.py /path/to/demodulated-cardlink.frames
# JSON metadata only; default no disk writes.

python3 tools/k6_cardlink_rx.py /path/to/demodulated-cardlink.frames \
    --out /path/to/accepted-cards
# Explicit opt-in: writes only fully checked cardlink-XXXX-CRC.pxk6 records
# with 0600 file mode and no overwrite.
```

**Do not pass a `.cf32`, raw RTL-SDR `.u8iq` or a voice recording** to
this tool and expect a decoded card. The input must already contain the
16-byte demodulated CardLink bytes. Existing firmware uses native
FD6818B FSK at nominal 1200 baud, and the precise physical bit/word
mapping and receiver framing need *separate* RF capture verification.
The native CardLink code itself notes that FIFO word byte order awaits
a real K6-to-K6 test.

## Validation

`tests/test_k6_cardlink_receiver.py` passes the following cases:

- Portable C `k6_card_air_encode/decode` **byte-exact parity** for BEGIN,
  DATA and END, and C/Python PXK6 CRC32/record validator parity.
- A complete multi-frame real-format PXK6 card.
- Word-swapped FIFO, noise and unaligned frames.
- Reordered, missing, duplicate and wrong-transfer frames.
- Corrupt CRC16, mismatched END metadata, malformed record CRC32,
  bad final DATA padding and non-PXK6 payload denial.
- Replay suppression and no automatic persistent writes.
- An explicit `--out` exports a validated card with a restrictive
  file mode and refuses to overwrite an existing record.

**11/11 dedicated tests passed**; the selected CardLink/card-format/air regression suite passed **39 tests, 3 skipped** with its required Python dependencies. Tests used a host C compiler and prerecorded fixtures; all radio, SDR and serial operations remained untouched.

## Next boundaries

The `plan.md` RTL-SDR/CardLink parent remains **open**. The next
meaningful step is an actual RTL-SDR FSK demodulator that takes the
new bounded I/Q capture, measures center/clock offset and bit timing,
and recovers 16-byte CardLink packets. Only after physical receive
tests and actual CardLink interoperability should we claim on-air
decoding. Inbox synchronization, screenshot-over-RF transport and
K6-radio transmit authorization remain separate gates.
