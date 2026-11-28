# Flux Catalog — first-time user and radio-feedback pass (2026-11-28)

Host/UI-only changes: no firmware image, serial protocol, SPI data, module loader,
or transmitter logic changed. No physical radio was accessed during this pass.

## What changed

- The Catalog landing page explains that Flux modules are **native K6 apps**, not
  browser apps. A three-step guide (open until the user confirms a serial port)
  directs beginners from compatible Flux firmware and cable selection to module
  selection, installation and the on-device Catalog. It also makes clear that
  viewing modules does not require a connected radio and installing does not
  start transmitting.
- The original Git/source add form is under an optional drawer: normal users
  can browse the existing projects without feeling required to supply a URL.
- The Catalog status filters have a short explanation of hardware-tested,
  experimental and blocked/in-progress. "Hardware tested" is not a promise
  that a binary will work on every firmware build.
- The "My radio" tab concentrates on module/library maintenance. Its duplicate
  status and VFO/tuning controls are removed, with a link to the dedicated
  Radio Control tab. Existing API endpoints remain for integrations.
- Library inspection, cleanup previews, destructive module removal, theme
  removal and install actions show an accessible animated waiting indicator.
  It is shown **after form validation/confirmation**, paints before the actual
  POST, preserves the clicked submitter's name/value, prevents double submit,
  and resets on back/forward history navigation. There is no invented
  percentage or implication that the radio replied before the server does.
- The Memories page shows an inline spinner for its asynchronous cable reads,
  location read and writes, and disables overlapping radio buttons as before.
- Radio Control automatically loads status/LCD on opening, refreshes the LCD
  every **five seconds** by default (user choices: manual, 3, 5, 10 seconds),
  and refreshes after key, frequency, VFO and mode actions. Serial operations
  from the page are serialized, buttons expose busy feedback, and screenshots
  wait briefly for keypad changes before capture. Refresh pauses while hidden,
  avoids overlap, retries after failures and survives back-forward cache.
  Unlike an actual stream, these are periodic still images of the last
  rendered radio LCD, and polling can still conflict with external serial tools.

## Boundaries and follow-up

- The optional `rigctld` bridge still owns an exclusive underlying cable
  session. The Catalog's radio controls share that session; library writes and
  firmware installation still require stopping the bridge first.
- Failed serial operations remain failures. The overlay indicates a **pending
  browser request**, not proof of hardware progress. A long operation can take
  time before returning an error or response.
- Live module execution and the stock firmware are unchanged. Remote control
  remains restricted by the Catalog's existing local access/session token
  rules. The virtual keypad does not synthesize PTT.
- Native modules carry radio-safety obligations; prominent compatibility and
  hardware-status copy does not replace genuine bench qualification.
- Hardware latency, actual serial contention during polling, and older
  firmware screenshot support still need a separate physical radio check.

## Automated checks

`tests/test_k6_catalog_first_use.py` verifies page content, the deduplicated
My Radio tab, interval controls and browser state machine; the accompanying
Node VM mock exercises the full-page loading overlay (including confirmations
and submitter values), serialized LCD polling, key-triggered refresh and
visibility behavior. Existing Catalog, cooperative-runner, rigctld, live
serial and screenshot matching regressions are run together. No raw radio
captures or private connection settings are included.
