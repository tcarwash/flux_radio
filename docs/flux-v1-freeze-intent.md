# Flux v1: public interface freeze intent

**Status: proposal, not a freeze or a compatibility promise.** The current
API levels are development revisions. We intend to define a first public
Flux v1 after the current modem, Sotto, mode registry, IQ and storage work
settles. Do not renumber, delete interfaces, or invalidate working modules
on main merely because this note exists.

## Boundary

- Define a distinct public module ABI identity so pre-v1 binaries fail closed.
  Reset public API version to 1 only as part of that explicit transition.
- Prefer a stable base table with sized/versioned optional service groups and
  capability discovery, rather than cumulative experimental API levels.
- Specify RF/DSP, UI, storage, asynchronous services and cooperative
  cancellation; retain watchdog, integrity, replay, power and PTT safeguards.
- Select one live wire protocol. Keep the recovery/programming path distinct;
  its usefulness is not contingent on supporting old live protocol versions.
- Keep KUL2 user storage and a separately versioned, build-bound system bank.
  Do not casually change the physical layout or erase unidentified objects.
- Put migration/repackaging and historical format readers on the host where
  practical. Preserve stable module identities; recompile and reinstall
  executable modules against the new ABI. Preserve themes, memories,
  calibration and resources or provide explicit migrations.
- Default to live installation and cooperative execution for trusted local
  clients. Never imply that cancellation is a forced stop.

## Before freezing

Inventory actual ABI consumers and supported feature packs; settle resource
and packet contracts, complete Sotto and IQ hardware checks, audit the
resident and module compatibility branches. Measure matched clean-linked
Base and Base+Scan+Designer+Data (with/without IQ) builds on an isolated
branch. Treat potential 1–4 KiB resident savings as an investigation target,
not a measured result. Retain legacy build/recovery instructions and a tag
for the last pre-v1 toolchain. Verify mismatched binaries are refused, all
supported modules rebuild, recovery remains available, and storage migration
round-trips safely. Obtain explicit maintainer approval before the breaking
transition. Until then, continue normal development on the existing ABI.
