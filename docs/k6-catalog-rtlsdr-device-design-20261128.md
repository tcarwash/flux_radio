# Optional RTL-SDR receiver in Flux Catalog — staged integration

2026-11-28. This is a receiver integration foundation, not a deployed CardLink
or other modem bridge. The selected device is independent of the K6 serial
programming/control cable and of the firmware's on-board serial-IQ option.

## Stage 1: now implemented

- Device settings offers explicit **Discover RTL-SDR devices** and an optional
  device index (0–15), with session-only or remembered preferences.
- The native `librtlsdr.so.0` count/name/USB-strings queries are invoked only
  when requested, never during page load, and never call `rtlsdr_open`,
  `rtlsdr_set_center_freq`, `rtlsdr_read_sync`, or radio/serial functions.
- A local, CSRF-protected session must select and confirm a receiver. An index
  remembered on disk is displayed in a new session but **not auto-activated**;
  the user must confirm availability again. Hardware indexes can change after
  reconnecting, so serial numbers are displayed when available and a future
  capture bridge should resolve a preferred serial to the current index.
- Receiver preferences use a distinct `rtl-sdr-settings.json` (0600), not
  `device-settings.json`; saving/forgetting serial settings and SDR settings
  cannot overwrite one another. A missing library/device is a reported
  unavailable state, not evidence of zero RF or a radio fault.
- All operations are local-only; discovery doesn't reserve the dongle. Other
  programs such as the Sotto Monitor may already have it open. No background
  polling, receive stream, TX action, or workflow change is activated.

## Follow-up steps (not yet delivered)

1. Build a **single-owner, receive-only SDR resource manager** with bounded
   capture, explicit frequency/mode choices, timeouts, USB cleanup and clear
   conflict reporting. Existing K6 serial-IQ and rigctld need their own
   independent resource leases. Respect external Sotto Monitor ownership and
   never auto-stop it. Use the proven native RTL receive stack; SoapySDRUtil
   is present but earlier investigations found unreliable plugin behavior.
2. Add an offline/virtual **CardLink** signal fixture and a receiver-side
   CardLink frame decoder. For real-air card exchange, K6 TX belongs to its
   separate, operator-controlled and bounded module workflow; RTL-SDR cannot
   transmit. A passive RTL-SDR can monitor broadcasts, but cannot send a
   card, screenshot or reply on its own.
3. RF screenshots without a serial cable are possible only if a compatible
   radio-side module encodes and transmits its display as an on-air message.
   A passive SDR cannot read the K6 LCD magically. Treat such transport as a
   separate protocol, capacity and authorization decision.
4. Implement an **inbox synchronization** contract with message identities,
   replay/deduplication, directional addressing and privacy controls, using
   bounded decoded RF messages. Background receive requires explicit user
   opt-in, and no automatic replying/transmitting should occur.
5. Hardware-qualify real receiver acquisition, drop/CRC continuity and
   contamination between applications before exposing any capture button.
   Do not infer RF success from a successful USB enumeration.

Stage 1 has only virtual device-enumeration and Flask session tests in
`tests/test_k6_catalog_rtlsdr_settings.py`. The integration parent task in
`plan.md` remains unchecked until its receive and application paths work.
