# Flux Catalog: Radio Control and optional rigctld

**Catalog-only change; no radio flash required.** This adapts the existing
physical-radio `research/live-radio-remote-ui` screenshot/keypad protocol and
the established `tools/k6_rigctld.py` bridge. Visual layout draws on the
Flux Radio Workbench emulator's LCD/keypad presentation. It does not turn the
emulator into the hardware backend.

Open the **Radio Control** tab after selecting the cable in **Device settings**.
Read live status, tune the active VFO, select VFO A/B, change supported modes,
request screenshots and send virtual keypad gestures. Screenshots use native
128x64 page-buffer bytes, presented enlarged using pixelated CSS. A screenshot
is the last-rendered LCD buffer, not an LCD-glass readback. These operations
never enter the legacy rebooting loader. Firmware advertises capabilities;
missing capabilities generate errors rather than unsafe fallbacks.

## Optional Hamlib server

The bridge is **off by default**. Press Start on the Radio Control page to
claim the selected cable once and launch Hamlib NET rigctl on loopback. The
suggested TCP port is **4533** because another radio/daemon may already use
Hamlib's conventional 4532. The port can be changed (1024–65535). Connect
clients with `rigctl -m 2 -r 127.0.0.1:4533 f`, or select Hamlib model 2
(NET rigctl) in a compatible application. No public bind option is exposed.

While active, web frequency/mode/VFO/LCD/keypad commands use the daemon's
**same `LiveLink`** under its internal transaction mutex. No second serial
session is opened. The bridge owns the same process-scoped advisory lock as
all normal Flux cable tools. Firmware flashing, provisioning, library
mutations, memory programming and standalone serial tools **are not proxied**
through the bridge; press Stop and confirm release before those operations.
Stop requests are explicit; if a worker does not exit in time, the UI reports
`stopping`, not a false successful release. Existing external rigctld daemons
are neither adopted nor terminated.

The Catalog process retains the daemon thread; it is not a system service.
Run a single Catalog worker (no automatic reloader) if using the bridge.
A process restart closes the listener and releases the OS cable lock.
Only local-loopback Catalog clients are enabled by default, and requests use
session tokens. Proxy/remote access requires an explicitly opted-in,
authenticated deployment. These tokens are **not user authentication**.

Safety: the managed Hamlib server is created with `enable_ptt=False` and no
native module-run permission. TX indicators are read-only; the browser
keypad API does not synthesize physical PTT. It inherits the radio's physical
key, sleep, TX, power and standby safety guards. Do not mistake an accepted
virtual-key request for a guaranteed completed UI action. Existing module
cooperative cancellation is separate from this page.

## Offline validation

`tests/test_k6_radio_control_catalog.py` covers image page-bit encoding and
PNG CRCs, CSRF/local-host gates, command validation, the optional bridge's
single serial lock and shared UI/Hamlib transactions, no-PTT behavior,
listener address conflicts and shutdown. Existing `test_k6_rigctld.py`,
`test_k6_live_remote_ui.py`, `test_k6_live_control.py` and the Catalog suites
cover the underlying protocol and menu behavior. No physical radio operation
was attempted as part of this integration; UI latency and live cross-client
behavior should receive a separate bench check before release.
