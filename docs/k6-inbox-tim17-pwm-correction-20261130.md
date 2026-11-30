# Inbox breathing recovery — KD32 TIM17 PWM1 on PB7 AF2 (2026-11-30)

## Diagnosis of dark LED in 2026-11-29 TIM3 image

The physically flashed `81bab9935f46236f` Inbox image booted, preserved 20
objects, and accepted `SERIAL TEST 1`, but the operator reported **no
flashlight LED animation**.

An incorrect cross-family mapping motivated that experiment:
PB7 **AF10 TIM3_CH4** was taken from an **STMicroelectronics STM32F328
Cortex-M4** datasheet, not from the K6's **KD32F328CB Cortex-M0** chip.
The Unicorn emulator proved only that timer registers were written, **not**
that the MCU pad was muxed to the correct waveform. The live LCD showed
`INBOX 1/1 NEW 1` with `SERIAL TEST 1`, confirming a real unread
notification. This failure is **pin/output routing, not notification
delivery**.

## Read-only and temporary physical probes

Read-only RAM module `c/k6/mod/led_timer_readonly_probe.c` showed
PB7 output-mode GPIO and both TIM3/TIM17 clocks off while executing.
That observation alone is not proof of prior timer activity, because the
native host releases its notification timer before a RAM module begins.

A carefully bounded **API1, cable-only RAM module** (no SPI write, no
RF, no install) `c/k6/mod/led_af_ram_probe.c` then borrowed **only the
previously idle TIM17** and PB7 for a few milliseconds. It checked timer
counter activity and directly sampled PB7 IDR against the counter,
restored mode, alternate-function register, GPIO output and TIM17
clock on exit. It was emulator-tested for ownership/cleanup first:

- First physical test with TIM17 PWM2 CCR1=500: **AF1 no PWM**, while
  **AF2 and AF10 showed inverted polarity**. The earlier LED DEMO had
  treated this opposite polarity as an outright hardware-PWM failure.
- Second physical test with TIM17 **PWM1** (OC1M=6, OC1PE=1),
  complementary output **CH1NE** (CCER bit2) + master output enable
  **MOE** (BDTR bit15), CCR1=200/1000:
  **PB7 GPIO IDR FOLLOWS; TIM17 counter ACTIVE; AF1 NO PWM;
  AF2 PWM POSITIVE; AF10 PWM POSITIVE.**
- Both runs returned normally (result bitmask `6`) to idle RX,
  PTT off, battery ~7.83 V, and released the bench lock.
- Evidence in Git-ignored
  `.local/inbox-tim3-pwm/physical-led-af-ram-probe-v{2,3}.log`.
- This is a **real MCU pad-level correlation** for the TIMER17 PWM1
  path, much stronger than register-only Unicorn simulation. It
  does **not** prove optical smoothness or measure average LED current.

The most conservative proven route is **TIM17_CH1N + PB7 AF2**,
with PWM1 CCR1 up to 200/1000 (20% duty). The existing documented
GPIO BSRR manual light remains unchanged.

## New opt-in, hardware-driven firmware

`K6_INBOX_TIM17_PWM=1` requires native Inbox and forbids mixing
with the failed `K6_INBOX_TIM3_PWM` or old main-loop
`K6_INBOX_LED_BREATHE` modes.

Source overlay:
`firmware/k6-aura/apply-inbox-led-tim17.py`

Reproduce offline without interacting with a radio:
`sh tools/k6_inbox_tim17_pwm_build.sh`.

Diagnostic binary:
`.local/inbox-tim17-pwm/flux-inbox-tim17-pwm.bin`

- Build ID: **`e40d3d2f221b84f3`**.
- SHA256:
  `bd1bd8922aa4ea5902930651cdb7cb3eba22fe7ddd2ff83840c094fa93db980d`
- 122,004 B / 122,880 B, **876 B flash free**;
  **352 B RAM0 free**, **11,776 B** module arena and
  **976 B** C-owned API27 resident.
- Same opt-in native Inbox, serial test command 0x87,
  Designer, Scan, FSK RX and module/cable services as prior
  diagnostic. Optional FSK configuration controls and raster boot
  splash disabled to fit flash; no Sotto.
- PB7 is switched to AF2 TIM17_CH1N while unread and not
  manually overridden. TIM17 is configured without any timer
  IRQ or DMA: PSC=95, ARR=999, PWM1, CH1NE+MOE, CCR1 envelope
  over four seconds (2s quadratic rise / 2s fall), maximum
  200/1000 duty. **Timer hardware maintains the 1kHz carrier**
  across UI/serial foreground operations.
- TIM17 is claimed **only if its RCC APB2 clock is already OFF**.
  Acquisition resets only the borrowed timer after that check.
  On manual LIGHT ON, Inbox ACK/dismiss, TX, sleep or module
  launch, it stops the timer, disables complementary output
  and MOE, restores PB7 GPIO output and original AFRL, and
  gates off the timer clock. It may reacquire after module
  return only when the clock is free. Native modem/capture
  module TIM17 ownership has precedence.
- Does not use TIM3, TIM14, a new interrupt, DMA, SPI writes,
  LCD GPIOF PF7 backlight, or RF TX/RX indicator LEDs.
- This new firmware has not yet been optically qualified on the
  physical K6; live AF2 correlation above is specific to the
  temporary diagnostic.

## Offline qualification

- `tools/k6_inbox_tim17_pwm_fullboard.py`: linked Cortex-M0 binary
  verifies GPIOB PB7 AF2, TIM17 clock gating, PWM1/CCR1/PSC/ARR/
  BDTR/CH1NE, foreign TIM17-owner refusal, manual LIGHT override,
  resumed notification after manual off, local Inbox ACK stopping
  PWM, no simulated TX or SPI changes.
- `tools/k6_inbox_serial_fullboard.py`: serial notification
  create/dedup, remote MENU/# denial, physical ACK/dismiss.
- `tests/test_k6_inbox_tim17_pwm.py`: opt-in build gates,
  pin/timer source contract and 4s 20%-peak envelope.
- Full native-Inbox exact-image audit checks six API27 scenarios,
  virtual cable KUL2 lifecycle, native Inbox and hotkeys:
  `.local/inbox-tim17-pwm/exact-image-audit.json`.
- The full exact-image native-Inbox audit passed **all five suites**:
  keypad ACK/dismiss, trusted failed-packet deduplication, six
  API27 workloads, virtual KUL2 cable install/readback/removal and five
  hotkey/menu cases. Minimum sampled stack margin **2,584 bytes**
  in module workloads and **2,072 bytes** in virtual cable runs.
  Focused source and unit tests **50 passed / 1 skipped**.
- Additional compiled full-board RAM-run-owner test validated that,
  with a serial notice unread and TIM17 PWM active, a temporary
  live RAM module saw TIM17 OFF while executing and the Inbox indicator
  resumed afterward. Evidence:
  `.local/inbox-tim17-pwm/fullboard-tim17-ram-ownership.json`.

## Physical radio flash and serial smoke test, 2026-11-29 PST

- **User's K6 was flashed with the opt-in TIM17 image above.**
  Preflight showed old failed-dark TIM3 build `81bab9935f46236f`,
  7.83 V, PTT false, normal RX standby and 20 KUL2 objects.
  A nonblocking `~/.cache/flux/bench.lock` was held throughout.
- Before flashing, read and preserved private local snapshots of the
  **4,096-byte** factory calibration sector at `0xF000` and
  **524,288-byte** packed KUL2 user bank at `0x110000`.
  SHA256 respectively:
  `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4`
  and
  `b30264cf776ef5f7f8db86896ef31ef134dc898f672f55de669be17997167ead`.
  Snapshots are private, Git-ignored, **never commit**.
- Stock UPDATE flash:
  `python3 tools/k6_install.py --port /dev/ttyUSB0 flash .local/inbox-tim17-pwm/flux-inbox-tim17-pwm.bin`;
  wrote all **120/120 KiB**, exited code 0, automatically restarted.
  No manual power cycle.
- After restart, live serial and installer status reported the exact
  new build ID **`e40d3d2f221b84f3`**. Both protected SPI regions
  read back **byte-for-byte identical** to their immediately preceding
  preflash snapshots. KUL2 inventory still showed **20 objects** and
  unchanged byte allocation/free/padding statistics.
- `LiveLink.inbox_test(1)` returned `created`, and an immediate repeat
  returned `duplicate`. This is a fixed **RAM-only, no-RF/no-SPI**
  message `SERIAL TEST 1`.
- Final radio status: **idle RX, transmitting false, battery 7.83 V**,
  VFO A 446 MHz USB and VFO B 446 MHz FM. Unread notice left
  active. Bench lock was explicitly released; interactive shell exited.
- Physical hardware logs and screenshots in Git-ignored
  `.local/inbox-tim17-pwm/`: `physical-flash.log`,
  `physical-preflash-status.json`,
  `physical-postflash-status.json`,
  `physical-postflash-inventory.log`,
  `physical-after-notice-status.json`,
  `physical-vfo-before-notice.bin`,
  `physical-vfo-after-notice.bin`, and two **private** SPI snapshots.
- VFO screenshots before and after inserting the unread message
  were unchanged. The VFO unread badge remains a separate open UI defect.
- **Initial physical visual result: improved.** With the corrected TIM17
  firmware running and `SERIAL TEST 1` unread, the operator reported
  **"that looks better"** after observing the white flashlight. This
  establishes an improvement versus the visibly choppy software-PWM
  and dark TIM3 builds, but does not quantify optical jitter or confirm
  a precisely measured 20% peak.
- **Still pending:** physical manual LIGHT override to steady full
  brightness, LIGHT-off resume, and physical Inbox MENU ACK/LED-off.
  The unrelated VFO unread badge remains unresolved. No RF/PTT
  transmissions or timer-conflicting modules were executed.
