# Flux Catalog developer / bench module visibility

2026-11-28. The Catalog's user-facing shelf now omits **explicitly curated**
RF diagnostics and test apps from its default browse/search result. A visible
**Show developer / bench tools** checkbox restores them immediately and
updates the project and installable counts. The setting is intentionally
session/page-local; it does not override any device install, flash, transmit,
access-control, or module authentication safeguards.

The only modules hidden by default are those in
`config/flux-catalog.json` with `local_metadata.<name>.audience = "bench"`.
Currently curated: `rflimits`, `rfbaseb`, `rffskrx`, `rffsktx`, `clkget`,
`rxmap`, `stockfont`, `rtls`, `powlab`, `standbylab`, `wfilab`. They remain
in `ModuleStore.catalog()` and direct `/repo/<id>` details; no binaries,
source entries, local package files, cached manifests or SPI objects are
deleted. A developer-only note is shown on each relevant detail page.

**Do not infer bench visibility from `experimental`, `wip`, or a module
name.** CardLink, APRS KISS RX, SURF, Groundwave and other user-facing
projects remain on the normal shelf, regardless of whether their hardware
port is unfinished. Likewise, custom/external sources are not hidden unless
explicitly and correctly tagged by an owner. Any future status/role
classification must be reviewed as metadata, not synthesized by matching
"probe" or "test" substrings.

Checks: Flask render and direct-detail tests, explicit policy membership and
install-compatibility invariance, plus a Node VM browser test exercising
search + status filters + hide/show with live counts. Physical-radio tests
are unnecessary for a presentation-only feature.

Possible follow-ups: a reviewed *module role* taxonomy (user, laboratory,
developer, obsolete) with user-configurable filters, per-module advanced
requirements, and a safe archive workflow. Do **not** delete a module from
KUL2 or SPI on the basis of Catalog visibility metadata.
