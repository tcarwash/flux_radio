# KUL2 inbox ownership and guarded transactions

This checkpoint reserves logical object ID **240** for FIN1 in
`c/k6/user_object_ids.h` and the matching host namespace. This is a
source-level reservation, not a claim that any existing radio has a free ID.
No physical address is assigned and no radio was accessed.

The current module/theme/page/deck loader exposes IDs 0–31. The KUL2 directory
supports IDs 0–254. Other high IDs remain unassigned, not guaranteed free.
Existing opaque objects must survive compaction, backup and restore.
The generic low-level allocator remains intentionally format-agnostic; the
typed theme helper now rejects IDs outside the existing module-slot range.

## Guarded host-only adapter

`c/k6/mod/k6_inbox_store.h` implements read, save and logical remove using the
existing KUL2 transaction API. It is not a module ABI or serial command, and
is not yet linked into resident firmware. All buffers are caller-owned,
disjoint and correctly sized; no static queue or heap allocation is added.

Every operation requires explicit consent and exclusive access (the future
host must actually acquire the storage lock and enforce its TX/PTT guards;
the booleans are assertions, not a lock). It reopens the directory before
each operation, refuses legacy or invalid media, and accepts only an absent
ID or a fully validated version-1 FIN1 payload. A malformed, opaque or
future-version object at ID 240 is a hard collision, including for removal.
CRC is corruption detection, not proof of origin. A valid FIN1 at that ID
is treated as an existing inbox. No auto-format, auto-relocation or retry.

Save skips byte-identical updates, avoiding an unnecessary NOR transaction.
It does not rate-limit changed snapshots: write coalescing, endurance and
user-facing persistence controls are still needed. Remove is **logical
deletion only**: stale plaintext can remain in freed sectors and backups.

The offline preflight command:

    python3 tools/k6_inbox_store.py /path/to/existing-user-bank.bin

reports absent, valid_fin1, collision or unreadable, without printing
callsigns or text. It never writes the backup or talks to the radio.
Inspect an actual backup before enabling persistence on an existing radio.

## Validation and RAM

Tests exercise the actual C allocator with simulated NOR: consent/exclusive
access, foreign-object preservation, invalid input, no-op writes, logical
remove, legacy theme range, stale directory reopening, compaction and
interrupted replacement. Native and Cortex-M0 compilation are covered.
The FIN1 validator was separated from restore so the ownership check needs
no temporary 240-byte notification shelf. The caller still needs a
1040-byte KUL2 directory and a 136-byte scratch buffer, plus input storage
for save and normal allocator call frames. The existing linked RAM gate
remains in force; this change does not claim the required scratch fits
the real firmware or solve the 976-byte resident shared-service allocation.

No actual SPI write, firmware flash, RF transmission or automatic Catalog
persistence was performed.
