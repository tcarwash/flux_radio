# IQ overlay with protected-stack live services

The catalog IQ configuration now uses K6_RAM0=stack, like ordinary Base. The
build-bound IQ overlay uses a 4096-byte DMA ring and 6912-byte scratch region
in the 11776-byte arena; the diagnostic resident capture engine retains
its 8192-byte DMA ring. The raw buffer and UART queue capacities are unchanged.
IQ capture is an exclusive cable operation; live module mutation is a separate
standby transaction. Channel/settings pages occupy at most the first 4096
bytes, leaving the remaining arena available to borrowed UI stacks. C static
assertions and the linked page contract test enforce the memory bounds.

Measured CE/Flux at parent 3735ac4b:
- Base+IQ: 98904 bytes, 6628 bytes main stack.
- Base+Scan+Designer+Data, no IQ: 119360 bytes, 6232 bytes main stack.
- All four + IQ: 122112 bytes, 768 bytes flash remaining, 6228 bytes main stack.
- IQ page 2668 bytes; channel 1596, settings 1224.

Compiled Unicorn live control, RAM run, and live library mutation: 3 passed
(no skips). Targeted tests: 112 passed under the emulator environment;
two missing Flask/Pillow dependencies were resolved by running the relevant
tests and catalog profile suite under the catalog's Python: 14 passed.

No hardware was flashed or accessed. The actual IQ DMA streaming throughput
and loss characteristics with the shorter ring are NOT qualified by these
tests. On the bench, compare identical raw, 8-bit and 6-bit IQ captures to the
old 8192-byte-ring build at each used ratio and baud, including long captures.
Record overrun/uncertain/DMA-error/TX-drop counters and host continuity, and
recheck live install after leaving cable mode. Do not claim lossless streaming
until that test passes. No changes to Sotto, user-store format or system-bank
layout. Rebuild and provision all build-bound system pages after flashing.
