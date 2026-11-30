# Reused Aura API27/native Inbox overlay repair — 2026-11-29

## Symptoms and root cause

A normal pack build from the existing generated Aura checkout failed at:

    Applied shared CW and managed CTCSS/DCS APIs (level 18)
    pager.rs: cannot locate FD6818B API level 18/19

The generated src/app/pager.rs already contained the **API27 composite
initializer** (27 if mailbox, 26 if mode registry, 25 if live serial, 24 if
configured FSK, 23 fallback). The API18–23 patchers only recognized a fixed
older initializer. Rebuilding the same generated checkout also exposed:

- The API26 registry patch prepended its selector again beneath API27,
  and the API27 mailbox patch then prepended its own selector, producing
  duplicated 27/26 clauses on repeated builds.
- The Inbox resident installer rejected its initialized extern block after
  the later TIM17 overlay added one gated unread-count declaration.
- The TIM17 patcher rejected its own previously installed, exact patches.
- The native Inbox key overlay inserted dispatch_inbox after the key
  headroom annotation, so a later build attached a second headroom marker
  to dispatch_settings and inserted another identical dispatch_inbox.
  That ultimately caused Rust error E0428.

These are generated **overlay replay bugs**, not failures of the C API27
contract or a deliberate change to the firmware ABI.

## Corrective changes

- firmware/k6-aura/k6_api_level_guard.py: accepts only the complete,
  uniquely located pinned API27 expression in MOD_API. The narrow
  normalizer collapses an exact repeated API27+26 selector and rejects
  malformed or unexpected expressions.
- Early EXPLORE header/engine/UI, managed CW/tone, action-beep, APRS,
  and live serial patchers accept an already-installed, fully checked
  higher API27 ceiling without changing or downgrading it.
- Mode registry and packet mailbox no longer prepend a second
  conditional selector to an already complete API27 initializer.
- Native Inbox installer recognizes the exact TIM17 unread declaration
  as a permitted later extension, not as an incomplete resident.
- TIM17 installer treats exactly one complete installed replacement as
  already present; duplicated or altered anchors remain errors.
- Native Inbox dispatcher installation respects the key headroom marker
  on dispatch_settings. The old byte-identical duplicate is repaired
  narrowly, and future replays cannot recreate it.

No generated checkout reset, hard clean, forced module removal, RF access,
SPI erase, firmware flash or origin push was performed.

## Reproduction and validation

The formerly failing invocation now completes on the same reused Aura tree,
without K6_AURA_RESET_GENERATED=1:

    cd /storage5/dev/ag7su-blowfang
    python3 tools/k6_pack_build.py base designer scan data --no-iq \
      --output /tmp/flux-inbox-api27-reused-retry

**Three successive complete pack builds passed** on the same checkout,
producing **122,004-byte firmware** (876 B free below the 122,880 B limit)
and SURF / Explore Scan / Cardlink / FluxTNC modules, with native Inbox
enabled automatically. The generated pager contains exactly one correctly
ordered API27 ceiling and the key source contains one dispatch_inbox and
one correctly placed headroom annotation.

Expanded regression: **103 passed, 1 skipped**, including native Inbox,
TIM17, API27 owner/gates/dispatch, module key, host mode/pack policy and
the new isolated replay tests in
tests/test_k6_reused_api27_level.py. A separate exact-image readiness
audit was also run; see /tmp/flux-api27-reused-readiness.json.

**Repeatability caveat:** generated pager.rs and keys.rs source hashes
still vary during successive builds because of other legacy intermediate
patches. The resulting full firmware files are otherwise identical except
for **8 bytes at offsets 121,908–121,915**, the embedded build-ID field.
That source churn merits a separate cleanup, but no longer blocks
successive full pack builds.

The full-feature build remains below the preferred **1.5 KiB flash reserve**;
the current verified image fits the existing 512-byte Inbox link gate.
Physical hardware qualification of this exact image has not been performed.
