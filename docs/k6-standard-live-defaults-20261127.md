# Standard catalog live defaults (2026-11-27)

Normal Base-derived catalog profiles now explicitly enable `K6_LIVE_SERIAL=1`, `K6_REMOTE_UI=1`, `K6_LEAN_TXDOG=1`, `K6_RAM0=stack`, packed KUL2, and the enhanced serial transport. The protected-stack profile is needed for live module staging, execution, installation and removal. Remote PTT retains the independent watchdog. The CLI and web catalog default IQ off. Low-level engineering build scripts retain explicit gates; no Sotto-specific source or profile was changed.

Explicit experimental IQ retains the prior `K6_RAM0=1` expanded-arena profile. It is not yet qualified for protected-stack live module mutations; the CLI and catalog disclose this. Do not interpret IQ-on as the normal live-install profile.

Measured CE builds, Flux theme, based on e036f75c:

- Base: 102,136 bytes, 20,744 bytes free; RAM0 audit passed with 11,776-byte arena and 6,632-byte main stack reservation.
- Base + Scan + Designer + Data: linked at 125,872 bytes; rejected by the 122,880-byte application cap (2,992 bytes over). No oversized image was published or flashed.
- 38 targeted pack, policy, installation and remote UI tests passed. Web planner test additions require Flask; on-device live installation and remote LCD remain to be exercised by the user.

The measured Base and four-pack entries replace their old flash estimates. Other entries remain historical and advisory until rebuilt. Do not remove live controls to make the full pack fit; trim resident code instead.
