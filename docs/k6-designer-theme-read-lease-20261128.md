# Theme-scoped Designer SPI lease — linked Cortex-M0 experiment

**November 28, 2026.** This is a *compile-flagged, bench-only* experiment
following the Designer SPI inspector in `0b7c329a`. **Sotto, API28–31,
the normal Catalog, the production build and physical radio were not
modified.** No firmware was flashed, no RF or PTT was used, and no GitHub
push occurred.

## Result

A selected, CRC-validated K6T theme in packed KUL2 can be read by a
specific, explicitly key-launched Designer helper during one synchronous
module invocation. It cannot use that grant to read the directory, another
KUL2 object, or the next byte past its own validated K6T body. Running the
same helper as a generic module does not grant this access, and a later
relaunch after a successful run cannot inherit a stale locator.

The actual full-board Cortex-M0 K6Board emulator passed **seven** cases,
including **Side 1 keypress** routing. The image remains inside the
122,880-byte limit, but with only **56 bytes free**; this is categorically
NOT a release candidate.

## Opt-in design

`tools/k6_theme_lease_probe.py` patches ONLY a specifically named copied
Aura firmware checkout. Building with `--cfg k6_theme_read_lease`
enables a host lease without changing the append-only module ABI.

A grant requires all of:

* An ordinary, foreground **key action 36** associated with the installed
  module in exact KUL2 slot **30**. Generic Catalog and serial launches
  do not set this action. `kl_load_action` must successfully load/check
  the module before the grant function runs.
* The executable name block must be exactly `K6NM` + `DESIGNER SPI`.
  The action must match the authenticated K6M's registration. This is an
  additional opt-in identity constraint, *not* a claim of code-level
  sandboxing or a stronger cryptographic proof.
* The user's selected Designer theme must be KUL2 logical slot
  0–8 or 16–31. Factory/no selection and reserved code/deck slots deny.
  The host resolves the validated packed directory or legacy slot
  using its existing `library_location` implementation.
* The physical extent must be inside `0x110000..0x18FFFF`. The K6T
  header must declare v6–v9 and 35–8192 total bytes, entirely within
  the logical object. The *existing native Rust theme validator* checks
  CRC and structural safety before the host grants anything. A bad
  header, invalid CRC, bad layout or wrong type denies.

On success, the host seeds exactly **12 bytes** into the same module's
existing `api->scratch` region: `K6TL`, version 1, logical theme ID,
little-endian declared length and little-endian physical base. No new
API table entry or API28–31 offset is introduced. This locator is not a
capability: the host maintains the actual permitted physical extent
internally. The probe module `designer_lease_check.c` (about 3.5 KiB)
uses `fl_read` to revalidate theme metadata and display the result.

The patched compact-host `mod_fl_read` preserves ordinary access to
the existing public `0x190000..0x1FFFFF` range. For any address below
`0x190000`, reads must be wholly inside the selected K6T body's exact
interval, from an active authenticated helper with a nonzero grant.
Overflow, underflow, directory, neighboring KUL2 objects and
cross-boundary reads deny without modifying output. The test helper
explicitly probes both adjacent bytes, a range crossing the final byte
and the first private-object sector.

The lease is consumed once when `run_module` starts. The scratch marker
is cleared before *every* module run to prevent stale reuse, the active
context grant is revoked on module return, and pending/active grants
are cleared when cable mode starts. The module's `tx_on` is refused
while the lease is active. This is a read-only inspection pathway.

## Evidence on the isolated linked image

| Measure | Native baseline | Theme lease enabled |
|---|---:|---:|
| Firmware flash | 122,132 B | **122,824 B** |
| Firmware flash free | 748 B | **56 B** |
| Free RAM0 | 356 B | 356 B |
| Borrowed module arena | 11,776 B | 11,776 B |
| Main stack reservation | 5,244 B | 5,220 B |
| Compiled C-owned shared resident | 976 B | 976 B |
| API27 callback symbols | 6 | 6 |

The measured cost is **+692 bytes of flash** and **24 bytes of stack
reservation**. The module's measured stack-free report in the seven
virtual runs was 3,748 bytes; the six existing module scenarios retained
a sampled main-stack margin of 2,620 bytes. These are observed workloads,
not a proof of worst-case ISR/stack or physical GPIO timing.

Full-board seven-case matrix:

1. Authenticated-action *laboratory* dispatch: valid selected theme,
   the helper reports `THEME LEASE VALID` (return 36).
2. Actual virtual **Side 1 short keypress** with action 36 in saved settings:
   successful module dispatch and the same valid theme.
3. Same module launched through an ordinary slot dispatch: denied (-6).
4. Action 36 with factory theme selected: denied (-6).
5. Action 36 with corrupt K6T CRC: denied (-6).
6. Same action and slot, but signed-envelope wrong-name module:
   no lease or out-of-scope read (-6).
7. Successful authorized launch, then second ordinary run of the
   *same K6M image in the same emulated boot*: stale manifest and theme
   read denied (-6).

All seven scenarios had no modeled CPU faults and no changes to the
seeded SPI. The original VFO unread LCD regression passed. Six
compiled API27/KISS/AFSK/serialstress/AFSKburst module scenarios passed
(main-SP margin 2,620 bytes), and cable V5 virtual KUL2 installation
and exact 252-byte readback passed (2,916-byte sampled main-SP margin).
The related Python/C test sweep passed **191 tests with 11 skips**;
the small opt-in static/compile tests are separate.

With the opt-in flag **disabled**, the same generated source still
builds to 122,132 bytes. A binary comparison with the prior baseline
found precisely **eight bytes changed**, all within the GNU build-ID
note; executable code and data bytes are unchanged. The prior
normal module SPI access floor remains in force.

## Critical limitations

- **The full-board image has a CRC-only laboratory module loader.**
  The emulator exercises the real `kl_load_action` dispatch/check
  path, not the radio's private SipHash signing key or a physical
  programmable side key. Do not treat this as proof of hardware
  authentication or safe real-radio installation.
- **Native modules are not sandboxed.** A malicious native K6M signed
  with a trusted key may access memory or SPI MMIO without using
  `api->fl_read`. The lease limits the supported API for cooperative
  modules, protecting against accidental or incidental cross-object
  access; it is not a robust confidentiality boundary against malicious
  native code. Strong inbox confidentiality would need isolation and
  permissions enforced below the native module execution layer.
- A helper with a forged matching name/action and valid signing authority
  could also satisfy the name/action checks. This is intended only for
  explicitly trusted/user-controlled native modules.
- The existing native Rust parser remains resident so normal Designer
  VFO rendering, custom fonts and boot behavior still work. **No flash
  was recovered**, and the experimental 56-byte remainder leaves
  essentially no margin for integration.
- No Catalog setting yet installs the helper or enables this flag.
  No existing module can use the new feature by default. No real
  RF/PTT, DMA IRQ, serial concurrency, prolonged run, battery-wake or
  hardware keyboard timing was qualified.

## Next engineering gate

Before considering the feature for a real firmware pack, recover at
least several KiB of independent flash headroom **without disabling
Designer**, and demonstrate that a module-side validation result can
replace resident parsing without a stale or unverified theme reaching
the normal 128×64 renderer. Review the native module threat model
separately from per-object API read scopes. Then validate authenticated
installed K6M signatures, cable lifecycle, physical PTT safety,
abort paths, and sustained stack/ISR load using a known-good recovery
route before any real radio flash.

Reproduction (isolated generated tree only):

```sh
cd /storage5/dev/flux-theme-lease-20261128
python3 tools/k6_theme_lease_probe.py /storage5/dev/aura-theme-lease-copy-20261128
# The overlay is single-use; already applied in that copy.
uv run --no-project --offline --with unicorn --with numpy \
  python3 tools/k6_theme_lease_fullboard.py \
  /storage5/dev/aura-theme-lease-copy-20261128/target/thumbv6m-none-eabi/release/aura-theme-lease.bin \
  /storage5/dev/aura-theme-lease-copy-20261128/target/thumbv6m-none-eabi/release/aura
```

Machine-readable test results and hashes:
`docs/evidence/k6-designer-theme-read-lease-20261128.json`.
