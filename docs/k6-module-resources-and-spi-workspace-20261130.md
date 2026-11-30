# Flux K6 signed module requirements and SPI workspace (2026-11-30)

## Status

The normal Base and full Base/Designer/Scan/Data firmware retains Inbox by default. SPI scratch writing remains OFF by default. Module resource declarations are checked during packaging, installation, and immediately before module execution. The experimental SPI handlers are an API32 opt-in only, not yet qualified on physical radio hardware.

## Signed declaration

Modules may declare K6_MODULE_RAM_SCRATCH (bytes) and K6_MODULE_SPI_WORKSPACE (bytes). Module-bundle appends a 16-byte K6RS v1 trailer within the signed K6M code payload. The layout is K6RS magic (4 bytes), version=1, flags=0, RAM bytes LE16, SPI bytes LE16, and six zero reserved bytes.

SURF declares 1836 bytes RAM and zero SPI bytes. The old 11776-byte module arena cannot accommodate its code, callbacks, and RAM state; the Scan profile's 12800-byte arena can.

For automatic-slot installs, the existing 24-byte K6AUTO1 identity marker follows the signed K6RS trailer. For prebuilt module sources, module-bundle accepts --ram-scratch and --spi-workspace, with an explicit --level. The manifest must match the signed K6RS trailer. Undeclared legacy modules remain supported, but absence of a declaration is not proof of zero scratch use.

The installer calculates remaining RAM after the signed module code, 24-byte K6M envelope, the 4-byte scratch alignment, 1040-byte host LCD callback stack and optional 24-byte automatic-slot marker. It refuses explicit RAM requirements that do not fit. The runtime rechecks the signed declaration before calling module code. SPI requests require real API32 support.

## Experimental API32 callbacks

- workspace_open(bytes): acquire one temporary run-owned lease, return 0 on success
- workspace_read(offset,destination,length): bounded transfer to module scratch
- workspace_write(offset,source,length): sequential append-only NOR program, verified by readback
- workspace_close(): release the lease, no automatic erase

These calls are appended after API28-31 and cannot be used on earlier levels. The host returns unavailable for the unused API28-31 stubs in this research profile.

## Physical isolation and wear constraints

The opt-in reservation is the final 4KiB sector of the existing system bank, 0x1FF000 through 0x1FFFFF, never the user KUL2 bank. The first 16 bytes carry a K6WS v1 marker and the exact firmware build ID; 4080 bytes remain as workspace.

A module can open only once per run and only for the amount granted in its signed declaration. Each read or write is 1..128 bytes and must use pointers within module scratch RAM. Writes are strictly sequential; overwrite is refused. The host closes a forgotten lease on module return.

Opening scans the entire sector for blank flash or recognizes an existing exact same-build K6WS marker. Unknown contents, partial foreign pages, corrupted headers, or another firmware build cause refusal before any erase or write. The host refuses on PTT, TX, or power-off. At most 16 reuses (erases) are permitted per boot. The feature is not wear-levelled and is unsuitable for persistent user data.

K6_SPI_WORKSPACE=1 requires K6_SYSTEM_INSTALL=0. The experimental legacy system-page writer still owns the whole system bank; both writers must never be enabled together. This is a gated provisional reservation, not a finalized production partition migration.

## Verification and deployment restrictions

Tests exercise trailer encoding, compiler-built SURF packaging, manifests, installer budget refusal, old module compatibility, and API32 host capability checks. A fullboard Cortex-M0 emulator executes a signed API32 module against virtual SPI and verifies correct writes, reads, collision refusal and zero changes outside the dedicated sector. The default full-feature build is compiled separately to prevent accidental API32 exposure.

No physical radio flash or RF transmission is authorized or performed by these offline tests. Before production, verify real installed system-bank contents read-only, revise/migrate the KSD1 installer boundaries, qualify interruption/erase wear behavior on a sacrificial sector, and measure physical stack margins.
