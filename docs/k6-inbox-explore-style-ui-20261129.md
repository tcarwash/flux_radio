# Flux K6: EXPLORE-style native Inbox UI (2026-11-29)

## Scope

An opt-in native Inbox visual redesign, replacing the single full-screen
notice with a compact EXPLORE-inspired screen on the actual 128×64 LCD:

- Inverted 11-pixel **INBOX** header, current item / total, **NEW** count.
- Up to four compact list rows (the exact C-owned notification depth);
  selected row is inverted. `*` denotes unread.
- **SYS** for trusted local system notices, **SYS!** for trusted local system
  errors; **MODEM** for external provider status, **RADIO** for directed
  received-message previews. This is a **provenance distinction**, not an
  inference from packet text.
- For a selected radio notice, **FROM [callsign]** and **VIA [mode]**.
  The callsign comes from the validated 8-byte sender field. Missing
  callsigns render **UNKNOWN**, not a fabricated identity.
- Numeric `Notice.source` is the existing 16-bit provider/mode ID.
  Known registrations are `1 → APRS-1200`, `0x0100 → SOTTO TEST`,
  `0x0101 → SOTTO RF` and `0x0200 → LOOPBACK`.
  Any other ID displays `0xHHHH`, avoiding invented labels.
  This is metadata reported by the receiving provider; these labels do not
  independently establish RF reception or provider authenticity.
- Bottom details contain the current notice's **24-byte ASCII preview**
  (the resident does not store full arbitrary-length message bodies).
- Bottom inverse footer summarizes **UP/DOWN**, **MENU ACK**, **# DEL**,
  **EXIT**, preserving physical-key semantics.

The image uses the existing compact text routine and fonts. No source
ABI, API27 callbacks, C notification layout (56-byte notice), C-owned
resident (976 bytes), settings record, KUL2 access policy, SPI persistence,
LED arbitration, modem TX or native packet receive path was changed.

## Safety and actual radio messages

The C shared service already supports `k6ss_rx_put`/ `k6ss_host_rx` with
a validated packet preview, explicit mode ID and zero-padded sender.
Those produce `K6SN_INBOX` (kind=4) only from accepted provider input;
they cannot impersonate trusted system notices.

**But not every installed modem currently calls that bridge.** In the
current full-feature firmware the ordinary API27 Rust receive path is not
automatically publishing inbox notices for all received messages. The
screen displays genuine sender/mode fields **when a provider supplies
them**; it cannot reconstruct caller information or text from arbitrary
raw RF or all audio/data modes. Connecting APRS, KISS and other RX
providers requires a separately validated decode-to-Inbox integration,
with no change to untrusted-provider privilege boundaries.

A native host-C regression also exercises the real `k6ss_host_rx` path,
checking that K7ABC / mode 1 / printable preview survives the private
copy API while a trusted low-battery event stays kind=SYSTEM ERROR,
source=0. An RX packet lacking a preview is accepted into RX but creates
no misleading message row (`tests/test_k6_inbox_metadata_bridge.py`).

No received payload may trigger local ACK, OPEN, RECHECK, menu navigation,
RF TX or a flash write. Reading the Inbox does not mark a notice read;
only a real local physical MENU ACK or # delete acts on its exact sequence.
The existing fast-RAM queue is volatile across a power cycle.

## Reproduction

From `/storage5/dev/flux-hotkey-stability-20261129`:

```sh
K6_GLYPH_PAGE_SHARE_OPT=1 K6_C_LTO=2 K6_RASTER_PAGE_RENDER_OPT=1 \
K6_RASTER_PACKBITS=1 K6_TEXT_DRAW_ITER_OPT=1 \
sh tools/k6_inbox_c_lto_build.sh inbox-explore-ui-text

/home/tyler/.local/share/flux-rf-venv/bin/python \
 tools/k6_inbox_explore_fullboard.py \
 .local/inbox-base-cost/inbox-explore-ui-text/flux-inbox-base-inbox-explore-ui-text.bin \
 firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura \
 --outdir .local/inbox-base-cost/inbox-explore-ui-text/screens
```

Full-feature image **build ID e744f5b7918d84f3** is **122,180 B** of
122,880 B (**700 B flash free**). The exact-image readiness audit passes
native local ACK/delete, trusted packet failure dedupe, six API27 module
workloads, and virtual KUL2 install/read/remove. Minimum observed main-stack
margin: 2,680 B (module) and 2,176 B (cable). Five compiled hotkey cases
and the factory/Designer VFO unread badge lifecycle also pass.

This is +920 B versus prior full-feature native Inbox badge checkpoint
(`d316d89b`, 121,260 B / 1,620 B free). RAM0 remains 352 B free;
arena remains 11,776 B and reserved main stack 5,344 B.
**The prior 1.5 KiB flash-reserve target is no longer met.** This is an
opt-in experimental usability build, not permission to make it standard
Base or a field release; size recovery and physical qualification remain
open.

The exact binary is
`.local/inbox-base-cost/inbox-explore-ui-text/flux-inbox-base-inbox-explore-ui-text.bin`
SHA-256:
`0b59cd48f22414734223bf8eb7b7288b21a27524b8ca3c8c9ae499df489ee208`.

## Emulator evidence

The compiled Cortex-M0 mock-board test seeds **only ephemeral virtual
resident RAM** with four synthetic valid entries: system low battery,
`RADIO` message from K7ABC via APRS 1200, modem status via LOOPBACK,
and a message with unknown sender/mode ID 0x1234. It uses real
keyscan/Menu/UP/DOWN/ACK/# and native C copy/gesture validation, draws
real 128×64 simulated LCD pages (saved as PNG screenshots), and asserts
that browsing does not ACK/erase, ACK applies only to the selected
sequence, dismiss shrinks the four-entry shelf, and no virtual SPI is
changed. It does **not** inject real radio data and is not physical
hardware qualification.

- `.local/inbox-base-cost/inbox-explore-ui-text/mixed-screens.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/screens/`
- `.local/inbox-base-cost/inbox-explore-ui-text/native.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/exact-image-audit.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/hotkeys.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/vfo-theme.json`

The 42 earlier source/build regressions and the new host-C metadata bridge
test all pass (**43 tests total**). The separate **diagnostic-only** compiled
image (serial Inbox injector enabled and optional FSK configuration controls
**disabled**) is 121,212 B / 1,668 B free, not interchangeable with the
all-feature candidate. Its serial full-board suite passes injection/dedupe,
remote ACK/delete refusal, local MENU/#, no SPI/TX; TIM17 full-board suite
passes PB7 AF2 PWM, module ownership, manual flashlight override/recovery,
and LED-off on ACK without IRQ/DMA. Evidence in
`.local/inbox-base-cost/inbox-explore-diag/serial.json` and
`.local/inbox-base-cost/inbox-explore-diag/tim17.json`.

The physical radio's USB serial adaptor was detected but the radio did
not answer either the live or cable protocol during this work. **No
radio flash, real RF TX, module install/remove or SPI write occurred.**
