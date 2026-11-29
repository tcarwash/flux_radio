# Catalog RTL-SDR: explicit, short receive-only I/Q capture

**Checkpoint:** November 28, 2026. **Status:** implemented and fake-device
tested, but not yet qualified against a physical RTL-SDR or CardLink signal.
No radio, SDR, USB or RF hardware was accessed during this work.

## What changed

The existing Device settings RTL-SDR selector now has two *manual* controls:

- **Receive and inspect:** return a local JSON summary containing sample
  count, center frequency, hash, approximate ADC RMS and clipped fraction.
  It is **uncalibrated**, does not identify a modem or imply a safe/clear
  channel, and never saves the captured samples to disk on the server.
- **Receive and download raw I/Q:** capture a new sample and return the
  actual unsigned-byte interleaved I/Q pairs to the browser as a
  `flux-rtl-iq-u8.bin` download. This is a fresh capture, not the preview
  reused. Downloads are **not encrypted**, may contain other operators'
  transmissions and should be handled accordingly.

Both modes are *receive-only*. They never issue K6 serial, PTT, TX, SPI or
flash commands, and selecting/discovering an SDR alone **does not**
open, tune or read the USB device.

The bounded v1 configuration is deliberately small:

| Property | Value |
|---|---|
| Sample rate | 1,024,000 complex samples/s, fixed |
| Center frequency | Explicit in the browser; 25 MHz–1.7 GHz |
| Capture lengths | 128, 256 or 512 ms |
| Capture chunk | 131,072 bytes (65,536 complex samples) |
| Max raw capture | **1,048,576 bytes** |
| Driver operation | Synchronous `librtlsdr` reads, short-lived child |
| Wall clock limit | **7 seconds** (parent kills hung child) |
| Tuner gain | Auto, bias tee explicitly OFF |
| Server data retention | No IQ file, download-only or discarded after JSON preview |
| Host | Local Catalog client on POSIX/Linux for v1; remote cooperative override cannot enable it |

For security and hardware stability, both the same-origin local host check
and the session CSRF token are required. An enabled saved numeric index
is **not sufficient**: the client must explicitly rediscover the receiver
after connecting it, and the session pins the selected index with its USB
serial. The capture process re-enumerates and verifies the unique serial
both before and after opening. Missing/duplicate serials, index changes,
busy-device errors, bad tuner configuration and short USB reads fail
closed and do not provide partial I/Q.

A per-USB-serial file lock in `XDG_RUNTIME_DIR` (or the user's cache
directory) serializes requests from participating Catalog profiles and
processes. It does **not** automatically coordinate with Sotto Monitor
or arbitrary other SDR programs that do not honor that lock. The usual
USB/device-driver busy failure remains possible and is reported without
taking over an existing user's radio or SDR session.

## Implementation

- `tools/k6_rtlsdr_capture.py`: bounded pure-Python/ctypes capture and
  killable child-process entry, detailed metadata and shared lease.
- `tools/k6_store.py`: local+token gated
  `POST /settings/sdr/capture`, session-scoped receiver identity,
  preview JSON and attachment output, no server copy.
- `tools/k6_store_templates/settings.html` and
  `static/sdr-device-settings.js`: explicit browser controls, errors
  and download; no automatic capture or polling.
- `tests/test_k6_catalog_sdr_capture.py`: fake `librtlsdr`
  using C-compatible ctypes pointers; no real device opens, close-on-fail,
  concurrency, serial swaps, duplicate serial, malformed options,
  timeouts, driver-stderr diagnostics, CSRF/local-only restrictions and
  manual browser response assertions.

The metadata line from the subprocess has a dedicated
`FLUX_SDR_RESULT:` prefix because the native tuner library writes
human-readable diagnostics to stderr. The parent rejects missing,
mismatched or corrupt reports instead of saving unverified bytes.

The raw binary format is *not* a `.cf32` stream. Convert to complex
floats for offline analysis with
`(uint8_I - 127.5) + 1j * (uint8_Q - 127.5)`, or scale to [-1, 1]
after conversion as appropriate. The center/sample-rate metadata must
be preserved separately; the file has no embedded header.

## Validation and remaining plan work

The targeted old/new catalog SDR tests passed on simulated USB and
Flask test clients. No K6 hardware or RTL-SDR was touched.

The parent plan.md item stays **open** until a real RF capture has been
verified, the CardLink (or other installed-mode) receiver decodes
payloads, the SDR is reconciled with Sotto Monitor ownership, and
privacy-aware inbox synchronization is tested. Screenshot-over-RF
requires an explicit radio-side transmitted payload; an RTL-SDR cannot
read the K6 LCD or transmit anything.

No firmware file, KUL2 image, radio configuration, or existing
on-radio module was changed in this checkpoint.
