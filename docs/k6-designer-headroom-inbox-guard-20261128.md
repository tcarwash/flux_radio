# Full Designer flash headroom profile and shared inbox corruption guards

**November 28, 2026 — local, opt-in ARM build / virtual hardware only.**

This checkpoint follows the 976-byte C-owned resident API27 mailbox and the
read-only factory VFO unread indicator (`1a80e65c`). **Sotto is not in
scope:** no Sotto code, services or API28–31 are altered.

## Findings: native Designer stays enabled

All variants were built from the same isolated generated Aura tree using the
same API27 resident, VFO badge, native Designer and low-level C archive.
The reference build is 122,096 bytes against the 122,880-byte firmware limit.

| Variant | Image size (bytes) | Flash free | Delta from original |
|---|---:|---:|---:|
| Existing `-Oz`, Designer enabled | 122,096 | 784 | baseline |
| Identical code folding, `--icf=safe` | 122,096 | 784 | 0 |
| Identical code folding, `--icf=all` | 121,968 | 912 | -128 |
| ICF all + theme `take` / geometry inlining | 122,032 | 848 | -64 |
| ICF all + LLVM machine outliner | 121,968 | 912 | -128 |
| ICF all + LLVM inline threshold 0 | 122,644 | 236 | +548 |
| ICF all + `-C opt-level=s` | 127,716 | **over** | +5,620 |
| **Corrupt-count guards, normal `-Oz`** | **122,132** | **748** | +36 |
| Corrupt-count guards + ICF all | 122,004 | 876 | -92 |

The aggressive ICF result is **experimental only**. `--icf=all` can fold
independently named functions with identical bodies, affecting function-pointer
identity. The linker does not consider this safe by default; the safer
`--icf=safe` yielded no savings on this image. Accordingly **no toolchain
or production linker flag was changed**. The outliner did not improve the
comparison, and `-Os` overflowed flash. No usable multi-kilobyte headroom
was found; moving more Designer functionality to SPI remains a proposal,
not a claimed implementation.

## Actual code hardening

The notification shelf already checked `index >= count` on reads and
erasures. Those checks were correct; no off-by-one fix was necessary.

The new defense is against a malformed **counter**, relevant when future
SPI inbox restores are enabled. Previously, `count > 4` could allow
`publish`, `expire`, `get`, `user_action`, `erase`, or the
LED policy to walk beyond the four-entry array. The helpers now fail
closed when `count > K6SN_DEPTH`; the LED policy requests the error
pattern (after honoring TX and battery priority). Normal state behavior
and the source quotas, expiry semantics, acknowledgement gesture and
message contents remain unchanged.

The bounded C unit test checks empty and full queue out-of-range reads,
an intentionally poisoned `count = 255`, unchanged result buffers,
no action intent, protected neighbor canaries and LED priority. It
runs with compiler sanitizers where supported.

This does not replace full validation of future persisted-snapshot
formats, nor does it make an interactive inbox available. There is still
no real VFO list/ACK screen, Catalog privacy control, LED hardware
ownership, or automatic inbox SPI persistence. A corrupted counter is
rejected, not automatically repaired.

## Linked/image regression

The conservative `-Oz` image links the same 976-byte resident owner
(including the 708-byte API27 packet bus) and six API27 callbacks. Free
RAM0 remains 356 bytes; module arena 11,776 bytes; main-stack
reservation 5,244 bytes. All related tests, virtual LCD, six module
scenarios and cable install/readback were checked with this unmodified
link profile.

The generated copy and any CRC-only test authentication are **not**
approved for physical radio flashing. Nothing was pushed or flashed.

The machine-readable evidence is in
`docs/evidence/k6-designer-headroom-inbox-guard-20261128.json`.
