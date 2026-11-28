# Receive-only IQ in Flux Catalog: implementation and qualification checkpoint

2026-11-28. Linked to the locally maintained, unordered `plan.md`.

## What is implemented

- Radio Control now contains an **offline IQ Lab**. It accepts a paired `.npz`
  and `.json` output from `tools/k6_iq_capture.py` as a local multipart upload;
  only exact two-member, bounded NPZ archives that pass `load_verified()` and
  have zero sequence/index/timestamp gaps, zero DMA/drop faults and matching
  sample counts are displayed. The upload endpoint is local-session and
  CSRF-token restricted, with 8 MiB archive and 1 MiB metadata limits,
  transient analysis files, and `Cache-Control: no-store`.
- A 128-bin relative-amplitude spectrum and 48-row maximum waterfall are
  computed from *reported mean sample rate* (not an exact RF or ADC clock).
  Spectrum power is relative to the signed IQ digitizer range; amplitude
  **is not RF dBm**. The strongest represented FFT bin is approximate and
  may be a modulation sideband, not a carrier. A constant/no-signal capture
  produces no claimed frequency peak. The UI shows frame/sample counts,
  discontinuity qualification, clipping indications and approximate duration.
- An optional experimental narrowband-FM discriminator renders playable
  **8-kHz PCM16 WAV** directly in the browser; it never keys RF, transmits,
  changes firmware, or claims intelligible audio. Audio files are held in
  memory only until replaced or the tab closes. The receive chain, sample
  clock, noise floor, deviation and filtering need physical measurements.
- An additional opt-in **live receive-only capture** section is gated by
  server environment variable `FLUX_CATALOG_IQ_LIVE_ENABLED=1` (default off),
  a locally authorized Catalog session, an explicit checkbox, a confirmed
  bounded 0.5–3.0 second RX-only request, and a valid VHF/UHF frequency.
  The feature requires a firmware build with optional serial IQ and its
  corresponding SPI system pages; the general live capabilities response
  does not currently distinguish this IQ subfeature, so no capability claim
  is inferred solely from `LiveLink.capabilities()`.
- Live capture uses the existing tested `k6_iq_capture.capture()` path under
  the canonical **process-wide port lock** (8-bit IQ, ratio 8, 500 kbaud,
  fixed mixer configuration), with a single owner-scoped job per Catalog
  process. The UI suspends its own LCD polls, key sends and Hamlib actions;
  server control endpoints reject while capture/return is unresolved. The
  bridge is **never auto-stopped**; users must stop it themselves. Other
  processes and tabs rely on the shared port lock for exclusion.
- If acquisition, completion, cleanup or analysis fails, the live job marks
  its device state **uncertain**, with no presumed successful reset. Another
  capture stays blocked until a user-initiated read-only `LiveLink.status()`
  confirms awake RX standby. Such a recheck does not retroactively prove
  that the failed capture's data was valid. Worker tempfile files are always
  cleaned up after the job; only a bounded derived preview is kept until
  replacement or process exit.

## Why it is still experimental

The route and worker have been tested with synthetic IQ archives and injected
fake radio capture runners; this is **not** confirmation of hardware support,
IQ-stream throughput, proper serial baud restoration, RF calibration, audio
quality or actual rigctld coexistence on the physical K6. Default-off is
intentional until an attended receive-only qualification on the K6.

The physical qualification must examine the actual firmware feature set,
check the rigctld bridge and shared bench are idle, use a known RX carrier
at the selected frequency, then confirm no TX, cable/radio responsiveness,
continuity, clipping, valid demodulated tone and successful live LCD/rigctld
operation after capture. If a session fails or is uncertain, do not retry
until the radio is examined and the **read-only recheck** succeeds.

## Tests (all without physical hardware)

- `tests/test_k6_catalog_iq_view.py`: waveform and spectrum fixture,
  an FM-modulated tone, sample counts, time-bin ordering, missing-data
  rejection, no-signal peak behavior, upload, token/host authorization and
  disk-free temporary analysis.
- `tests/test_k6_catalog_iq_jobs.py`: admission and range checks, bounded
  owner isolation, bridge refusal, control suspension, successful job,
  failure/uncertain state, read-only recovery and default-off gate.
- `tests/k6_catalog_ui_behavior.cjs`: active IQ job suppresses Radio Control
  requests and automatic screen polling; normal updates resume afterward.

No capture archive, secret, RF data, user setting or generated WAV was added
under Git tracking.
