# Flux Inbox: opt-in KUL2 logical-object snapshot format

**2026-11-28 offline checkpoint. Not installed, no user-SPI writes performed.**

The current firmware has insufficient free RAM0 for the complete 976-byte
shared service; see `docs/k6-shared-host-event-gate-20261128.md`. This small
snapshot codec instead explores retaining private inbox history inside an
existing **KUL2 logical object** using the real crash-consistent allocator,
without inventing a raw NOR sector, changing the current directory layout, or
adding resident queue data to an existing build.

A follow-on source-level reservation and guarded adapter now use logical ID
240; see `docs/k6-inbox-storage-ownership-20261128.md`. The original codec
remains address/ID agnostic and the radio has not been inspected or written.

## FIN1 object payload (version 1)

`c/k6/mod/k6_inbox_snapshot.h` encodes only opted-in, user-readable `INBOX`
notices from the bounded queue. It does not persist SYSTEM errors, transient
MODEM status, executable intents, modem TX frames, or the host's physical
activity state. The packed object occupies **16–136 bytes** depending on 0–3
inbox entries, and each item is stored as a fixed 40-byte record. This fits
inside one logical KUL2 user-store object; the allocator may still reserve a
full 4096-byte NOR sector, with its own transaction/CRC and directory.

| Byte offset | Length | Content |
|---|---:|---|
| 0 | 4 | ASCII `FIN1` magic |
| 4 | 1 | Version = 1 |
| 5 | 1 | Entry count = 0..3 (reserves space for a system alert in RAM) |
| 6 | 2 | Reserved = zero |
| 8 | 4 | Last generated local notification sequence, little endian |
| 12 + 40*i | 2 | Modem/source ID (nonzero) |
| 14 + 40*i | 4 | Producer nonce; deduplicates messages across reboot |
| 18 + 40*i | 1 | Unread flag = 0 or 1 |
| 19 + 40*i | 1 | ASCII text length = 1..24 |
| 20 + 40*i | 8 | Canonical callsign (uppercase alphanumeric, NUL padded), or all zero |
| 28 + 40*i | 24 | Printable ASCII message; zero padded |
| final 4 | 4 | CRC32/IEEE of all preceding bytes, little endian |

The C encoder/decoder is freestanding Thumbv6-M-compatible, with no heap,
libc imports, RF, PTT, serial access or direct flash operations. The Python
`tools/k6_inbox_snapshot.py` decoder provides a read-only future Catalog
adapter and **requires explicit consent** to return plaintext callsigns and
messages. The CLI also requires `--show-private-inbox` before displaying
content; it cannot program a radio.

### Privacy and recovery semantics

- The user must **explicitly opt in** both when encoding and restoring.
  There is no default automatic storage. The payload is **plaintext** in
  unencrypted NOR: it must not be silently collected or exposed by the
  Catalog, SDR tools, or connected hosts.
- Restoring is permitted **only into an empty queue**, so transient system
  errors are not erased by a late persistent-object read. It creates only
  ordinary inbox entries with an OPEN **intent**; nothing launches a module,
  acknowledges an RF packet, or transmits.
- The old unread/read flag and producer nonce survive recovery. A duplicate
  message stays a duplicate; acknowledging it before storage remains an ACK
  after restore. The sequence allocator advances from the stored generation.
- Expiring messages are explicitly retained until user deletion if the user
  chooses persistence: their per-boot TTL is *not* stored or assumed to
  represent elapsed wall time during power-off. Restore sets TTL to 0. An
  actual integration must disclose this retention choice in its settings.
- CRC32 and KUL2 directory integrity detect random corruption, **not
  authenticity or encrypted privacy**. An attacker able to rewrite flash
  and recompute CRC may change ordinary inbox text. No external content is
  considered a firmware command or trusted system event.
- Invalid callsign padding, nonprintable bytes, duplicates, missing source,
  unsupported versions, bad counts, modified CRC, per-source quotas and
  trailing garbage are rejected before mutating the queue. A failed decode
  leaves RAM state untouched.

### KUL2 object ownership

The codec itself has **no fixed logical object ID** and must not overwrite an
existing object belonging to modules, Designer themes, cards, KISS or the
Catalog. The allocator already supports IDs 1–254; integration must reserve
an unused ID through a reviewed central namespace, confirm compatibility
with existing banks, request explicit user consent for persistence, and
provide a safe remove/export/disable path. **ID 200 appears only in fault-
injection test fixtures**, not in runtime code or a proposed reservation.

`tests/test_k6_inbox_snapshot_kul2.py` exercises the real C `user_store.c`
allocator using an in-memory 512 KiB NOR emulator. It explicitly formats
only the **simulation**, stores the FIN1 payload alongside unrelated test
object ID 17, reads both back, and cuts power during every step of a
replacement write. After recovery the inbox is either the complete original
or the complete new object; the unrelated object remains byte-identical.
The tests also check C encoder and Python decoder parity, message quotas,
authenticated-gesture separation, malformed/forged data, opt-in requirements,
empty-snapshot tombstones and M0 cross-compilation.

## Still open

This does **not** solve the linked 356-byte free-RAM0 budget, allocate an
actual object on physical SPI, or wire radio/Catalog read/write/ack operations.
There is no tested physical flash endurance, wear budget, power-cycle
measurement, or user-facing privacy control. Next steps are explicit
namespace allocation, firmware ABI-safe storage ownership, bounded
sector-cache/RAM audit, Catalog opt-in controls and physical testing.

No actual radio flash, RF transmission, or SPI mutation was performed.
