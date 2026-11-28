# Packed-platform hardware test plan (experimental)

**Default: offline only.** Run `python tools/k6_hardware_test_prep.py --run-tests` before connecting a radio. With an existing radio-specific SPI backup, add `--backup /private/path/to/backup.bin --report /private/path/to/preflight.json`. This script does **not** open a serial port, flash firmware, format SPI, or certify hardware readiness. Keep the report private: it includes the backup path.

## Stop/go gate before any radio write

- Confirm the actual board and **FD6818B (0x4829)** chip. A different variant is a stop.
- Fully charge the battery, verify a reliable programming cable, close other serial clients, and confirm a stable host power source.
- Preserve the original **2 MiB SPI backup**, its SHA-256, and the matching recovery firmware/archive on separate storage. Never substitute another radio's backup.
- Confirm UPDATE bootloader access and document the recovery procedure. There is no supported general-purpose full SPI restore; bootloader recovery cannot guarantee recovery of SPI calibration.
- **Stop if firmware capability attestation is unavailable.** `k6_pack_install.verify_pack()` currently fails closed for radio-writing paths. Do not bypass this safety check to make tests run.
- Keep antenna/dummy-load and RF measurement setup appropriate for the intended test. The first hardware session is receive-only; do not key the transmitter or automate PTT.

## Proposed manual first session (non-destructive)

1. Record radio board/chip, serial-port identity, host OS, git commit, pack-lock SHA-256, and cable type in a **private** test log. Do not record or publish secrets.
2. Run offline tests and verify the preexisting backup with `k6_hardware_test_prep.py`. If the backup does not exist, do **not** format or install; arrange an approved backup-first procedure.
3. Check radio boot, display, receive audio, VFO, and cable identification **without writing**. Photograph any errors and stop if behavior differs from expectations.
4. Review the exact proposed install artifacts and read-only preview, where supported. Require an explicit human go/no-go decision before each irreversible step.

## Later destructive tests (separate approved session)

Only after independent attestation and a validated recovery path: perform a controlled installation, verify post-write hashes/readback, cold boot, memory preservation, packed module loading, and interrupted-install recovery. Power-cut tests must use a sacrificial unit with verified recovery and must not be part of the first-session automation. Test each interruption stage individually and stop on the first mismatch.

## Failure handling

On mismatch, unexpected prompt, backup/hash error, lost serial communication, or wrong hardware identity: **stop immediately**. Do not retry writes, select FORMAT, or flash a different image automatically. Preserve logs and backups, then consult `docs/manual/recovery.md`.
