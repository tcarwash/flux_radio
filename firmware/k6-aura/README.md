# Flux firmware for the Baofeng K6

This directory builds Flux for the AG7SU FD6818B radio: the native VFO/channel radio with a local module catalog. Scan images include broadcast FM and Explore rendering and scanner services. The native Search feature remains in the base image. Satellite and SSTV are omitted; they can be added later as modules. The installed module picker is labeled **CATALOG**.

The startup splash shows the Flux wordmark, AG7SU/K6 identity, build version, and optional user boot text configured in the System settings. **System > About** shows the radio identity, active feature set, and exact linked flash usage and free space.

## Build

Required tools: Rust with `thumbv6m-none-eabi`, clang, LLD, LLVM binutils, Python 3, and the local 16-byte module signing key. The upstream source repository and revision are pinned in `build-fd6818b.sh`; Flux patches and feature gating are applied to that pinned source during each build.

```sh
K6_MOD_KEY_FILE="$HOME/.config/flux/k6-mod.key" \
  sh firmware/k6-aura/build-fd6818b.sh
```

The output directory is `firmware/k6-aura/out-fd6818b/`. The main artifact is `flux-fd6818b.bin`; module bundles are emitted beside it. Never commit the signing key or generated binary files.

The feature-pack builder and matrix use the same Flux base profile. The Scan pack delivers Explore through the local module catalog. Sotto remains a separate module/feature pack. Standalone Explore and pager images are reference-only and rejected by the FD6818B builder.

## Original FD6818 K6 full-host target (research)

The *same* complete Flux application/patch stack can also build with
the original FD6818 driver selected at compile time. Use the separate
`sh firmware/k6-aura/build-fd6818.sh` wrapper or the explicit target
`python3 tools/flux.py build --target k6-fd6818 base`.

Unlike the normal FD6818B build, the original-chip research profile
**always preserves factory NOR** and refuses TX. It will not run
Aura's destructive first-boot formatter, will not accept unverified
digital/voice feature flags, and leaves hardware flashing disabled.
Its module ABI is 23 but its module storage is intentionally
read-only pending migration of vendor assets.

Full discussion and validation: `docs/k6-fd6818-full-flux-port.md`.

### Original-chip K6 feature packs

The original FD6818 now uses the same `config/k6-feature-packs.json`
and `config/k6-service-gates.json` as the FD6818B. Both variants
resolve the same pack graph, defaults and services. The additional
`config/k6-hardware-pack-support.json` lists per-radio hardware gates;
this is not a fork of the pack catalog. The original-chip profile
currently compiles Base, Scan and Designer, while Data, Sotto and OTA
are blocked until RF and flash-storage validation. Pack modules remain
pending installation because stock factory NOR is read-only.

`python3 tools/flux.py plan --target k6-fd6818 scan designer` shows the
shared graph, hardware restrictions and pending modules without
building or writing to hardware. Full builds still require explicit
service/profile selection; no automatic flashing occurs.
