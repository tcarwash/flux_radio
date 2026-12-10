# Non-executable system upload staging — 2026-12-09

Research layout reserves the final four 4 KiB sectors of the existing 400 KiB
system bank: `0x1fc000..0x200000`. Directory + executable payload range is
`0x19c000..0x1fc000` (384 KiB); user/card/calibration ranges are unchanged.
`ks_entry_research` rejects executable page pointers into, or crossing into,
staging before payload reads. The research bank packer uses the same limit.
Legacy `ks_entry`, installer and catalog remain unchanged; the historical
installer erases all 100 system sectors and must never coexist with an
active staging transaction. No new radio command or release admission.

`system_stage.c` provides a typed volatile staging transaction over existing
checked NOR callbacks, up to 8216 bytes including envelope. Erase only the
four reserved sectors, verify erased bytes, accept strictly sequential
1..64-byte writes split at physical 256-byte program boundaries, verify each
write. Errors during writes revoke the transaction. No persistent commit
marker, no resumption or execution on reboot; reset leaves only inert bytes.
The next begin erases staging again. Caller must own the exclusive flash and
cable lease throughout. The transaction is not yet wired to the host ingress.

`km_tag_check_reader` verifies the exact original header+payload tag in
64-byte blocks, with original SipHash rounds/key in keyed builds and existing
CRC32+complement in cable-only builds. A placeholder key fails closed. No
signing oracle, execution or watermark mutation. `kst_verify` admits only
exact ABI1 level1 theme-install envelopes (flags 0x15, zero entry/telemetry,
permitted library slot, exact length, strictly newer serial than provided
highwater). The verified reader exposes only bounded payload bytes, <=64 B;
zero length is a no-op, flash read failure revokes the transaction. Inner
schema validation still required, demonstrated using original Designer
parser via its metadata bridge. Future host publish must own replay watermark
advancement, verify the actual destination slot/empty space and commit magic
last. No user slot writes or publish API here. Exclusive ownership is a host
precondition, not a proven physical lock; no protection against an out-of-band
flash writer during the transaction. CRC is integrity, not authentication.

## Measurements and verification

140 focused tests passed (native C + real Rust parser, existing Cortex-M0
parser/loader tests and signed loader regression). Test synthetic key only.
Coverage: maximum envelopes, all SipHash tail sizes, original contiguous tag
parity, invalid envelope fields/slot/replay, corrupt tags, valid tags on
invalid inner themes, read errors, partial program failure, all four erase
interruption points, no authorization after reset, bounds, page-directory
exclusion before SPI payload reads. Existing non-research loader stays intact.
Log `/tmp/flux-system-stage-final-tests.log`.

Isolated Cortex-M0 `-Oz -flto` comparison, retaining existing contiguous
verifier in both variants, with same wrapper dispatch and synthetic key:
CRC baseline 136 B / staging 1042 B (+906 B); keyed baseline 738 B /
staging 1892 B (+1154 B, compiler-builtins linked). These are standalone
harness code-size deltas, not measured combined firmware overhead. Artifacts
`/tmp/flux-stage-cost.hWlv5B`. Staging transaction struct is 20 B on ARM.
The latest previously linked four-page combined image remains 136768 B;
no new linked firmware measurement or savings asserted. Page 23 remains
unregistered. Next measure a full Designer page/host adapter with disjoint
stack, verified staging source, shared parser across boot/foreground/install/
remove and actual flash size, then decide if its net savings justify it.
Consider using already verified contiguous upload and staging its bytes
before parsing, to avoid duplicated streaming-tag cost in the first migration;
maintain the same authentication and replay boundary. The legacy whole-bank
installer must be replaced/guarded before enabling staging on hardware.
No physical reads/writes or changes to existing firmware/catalog artifacts.
