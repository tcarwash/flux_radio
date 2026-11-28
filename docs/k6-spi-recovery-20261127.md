# SPI inventory and recovery

Live and packed cable removal of ordinary K6M ABI-1 modules now checks the stored envelope shape and KUL2 extent, rather than its executable API ceiling. Installation, execution, page and resident checks are unchanged. The existing authenticated removal envelope and replay guard remain required. Unknown ABI, malformed headers and typed/reserved objects are not accepted by ordinary live removal.

The My Radio inventory reports 126 payload sectors (516,096 bytes), payload, allocated size, sector padding, free reusable capacity and largest contiguous free extent. The two KUL2 directory sectors, calibration and system bank are excluded. Deleted bytes need not be physically erased; reusable sectors are erased before allocation.

For unknown or obsolete objects requiring manual recovery, inspect a saved 512 KiB user-bank or 2 MiB full-chip backup:
    python tools/k6_user_store_migrate.py backup.spi --inspect

To prepare a NEW compact bank omitting a reviewed object, use its exact full SHA256 from the inspection:
    python tools/k6_user_store_migrate.py backup.spi reviewed.kul2 --drop-object 16:FULL_SHA256

Multiple explicit IDs are supported; reserved IDs, recognizable typed themes/pages/decks/residents and mismatched fingerprints are refused. A new output is created without changing the original backup. No radio restore is performed by this utility. Actual application of the reviewed image must be a separate backup-required restore operation, not a raw SPI write. Online recovery UI and defragmentation control remain outstanding.

Tested against simulated NOR including API-99 module deletion, protected objects, invalid length/slot, interrupted publication, allocation metrics and exact-fingerprint offline recovery. Physical test still required.
