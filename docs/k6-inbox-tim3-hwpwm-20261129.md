# Inbox flashlight smooth-breathing correction — autonomous TIM3 PWM (2026-11-29)

## Why the physical LED was choppy

The physically flashed native Inbox build `2c15506345181078`
from commit `f6f77412` uses GPIOB PB7 software PWM **only during**
each normal 10 ms main-loop idle window. Every UI/serial/SDR/module
foreground operation inserts an unpredictable long off-gap, so average
brightness can visibly jump and flash. The user observed choppy/flashy
breathing on actual hardware.

The older LED DEMO from 2026-11-23 (`3bfad988`) used the same
quadratic envelope and 20% peak duty, but ran the software-PWM carrier
**continuously within a dedicated module**, with no background UI work.
The user previously confirmed the earlier 20% demo looked smooth.
The subsequent `56fe7eda` research documented that the earlier
TIM17 pad test used **AF2** and failed. The STM32F328 pin-function table
lists PB7 / TIM17_CH1N on AF1, **and TIM3_CH4 on AF10**. That earlier
AF2 failure did not rule out hardware PWM. The KD32 clone's exact
on-board alternate-function output remains to be confirmed optically.

## New opt-in implementation

`K6_INBOX_TIM3_PWM=1` selects an alternative to
`K6_INBOX_LED_BREATHE=1`; selecting both fails closed.
The normal standard firmware and installed serial Inbox
image are unchanged.

The white **flashlight PB7** is switched to **AF10 TIM3_CH4**, with
TIM3 configured to 1 kHz PWM1 (PSC=95, ARR=999, CC4E).
The four-second quadratic two-second rise/two-second fall envelope
writes only TIM3 CCR4 every main-loop pass, with a maximum 200/1000
duty (~20%). **Hardware runs the PWM carrier continuously between
those updates**, unlike the previous 10 ms GPIO pulse bursts.
The main-loop 10 ms idle delay remains unchanged.

Arbitration and safety:

- Only acquired if TIM3's peripheral clock is previously disabled.
  If it belongs to another service, no timer or PB7 register is
  changed (the Inbox indicator fails dark).
- Before any installed module enters central `run_module`,
  the native flashlight releases TIM3, disables CC4E/IRQ/DMA,
  restores PB7's GPIO output mode and original AFRL, and gates
  TIM3's clock back off. It may reacquire after the module exits.
  This protects installed modules that use TIM3.
- Manual LIGHT ON **immediately releases hardware PWM** and
  drives full steady white with the original GPIO driver.
  LIGHT OFF resumes breathing if unread.
- Inbox ACK/dismiss, TX, power sleep, and empty Inbox stop
  hardware PWM and turn manual-off PB7 dark.
- **Never** accesses GPIOF PF7 LCD backlight, PA3 RX or red
  TX indicator; never claims TIM14 watchdog, TIM17 RF capture,
  NVIC interrupts or DMA channels; no new SPI writes,
  no change to the Inbox RAM queue or API27 resident.
- If an installed module leaves TIM3 enabled, future notifications
  remain dark instead of stealing that timer.

This is still experimental; although the MCU configuration follows
the documented STM32F328 alternate-function map, the actual KD32
PB7 AF10 PWM path is **not yet physically measured or verified**.

## Reproducible image and qualification

Source overlay: `firmware/k6-aura/apply-inbox-led-hwpwm.py`

Offline builder: `sh tools/k6_inbox_tim3_pwm_build.sh`
(uses only the pinned detached Aura build checkout; not the
user's main Flux tree and not a radio).

Diagnostic image:
`.local/inbox-tim3-pwm/flux-inbox-tim3-pwm.bin`

- Build ID: `81bab9935f46236f`
- SHA256: `b01eb6ec870a97dc75d6ef411ea75a0fc0ccfbc1403852db0c1253081260c91a`
- Size: **121,908 / 122,880 B**, **972 B flash free**
- RAM0 free: **352 B**
- Module arena: **11,776 B**
- API27 resident: **976 B**, single C owner
- Reserved main stack: **5,240 B**
- All native Inbox, remote serial test, Designer, Scan,
  API27/KUL2, and FSK RX capabilities retained. Optional FSK
  configuration UI and raster boot splash are still omitted as in
  the previous diagnostic build.
- 46 focused tests passed, 1 optional physical gate skipped.
- `tools/k6_inbox_tim3_pwm_fullboard.py` operates an actual
  linked Cortex-M0 firmware under a virtual K6Board:
  tests foreign TIM3 ownership refusal without a register clobber,
  timer clock and 1 kHz
  ARR/PSC/CH4 registers, PB7 AF10 routing, varied envelope duty,
  manual LIGHT takeover and restoration, physical Inbox ACK
  stopping PWM, RX/PTT idle, and unchanged virtual SPI. It is
  a **register/ownership** test, not an optical waveform test.
- The existing Inbox full-board serial lifecycle test also passes:
  create/dedup, remote ACK/delete prohibition, physical-key
  acknowledgement/deletion, no virtual TX/SPI changes.
- **Full exact-image native-Inbox audit PASSED** all five suites:
  local Inbox keys/ACK/delete, trusted modem-failure deduplication,
  six API27 workloads, virtual KUL2 cable install/readback/removal,
  and all five hotkey/launcher cases.
  The minimum sampled main-stack margin was **2,584 bytes** for
  API27 modules and **2,072 bytes** for virtual cable operations.
  Report: `.local/inbox-tim3-pwm/exact-image-audit.json`.
- Hardware timer test evidence:
  `.local/inbox-tim3-pwm/fullboard-tim3.json`.
- Software PWM remains available in the older, separately named,
  lab image for comparison and recovery.

## Hardware next step

**NOT FLASHED**. The physical K6 remains on the known-booting
`2c15506345181078` Inbox software-PWM build.

For an explicitly authorized A/B hardware test, flash this diagnostic
image with the existing stock UPDATE loader and bench lock. Verify
build ID, idle PTT, factory calibration and packed library readback,
then inject a serial test notice. Check whether PB7 actually
generates the expected smooth breathing (and not a stuck-dark LED).
Test steady manual LIGHT override, notification ACK stops breathing,
then run one non-TIM3 and one TIM3-using module on dummy-load/receive
as appropriate after separate module-compatibility review. Avoid
initial RF transmission or timer-conflicting modules until visual
PB7 behavior is confirmed.

If the timer route doesn't work, restore the prior verified image
rather than turning the software PWM back on silently.
