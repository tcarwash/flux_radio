# Flux K6 native Inbox — white flashlight LED breathing (2026-11-29)

**State:** Built and offline/emulator tested; **not flashed** to physical K6.
The connected radio still has the previously verified Inbox serial test build
`b13356fe73ae0e4d`, with its unread `SERIAL TEST 1` unless the
operator has physically acknowledged/deleted it.

## Correct physical pin and ownership

- **White flashlight LED = GPIOB PB7**, configured as push-pull and
  controlled through `board::set_flashlight_led(gpiob,...)`.
- **LCD backlight = GPIOF PF7** (different pin): NOT TOUCHED.
- **TX indicator** uses the RF driver; **RX LED** uses PA3:
  both are independent, and this change does not access either driver.
- `Flashlight::toggle()` retains the existing manual setting. When
  manual flashlight is ON, PB7 is steady ON at full brightness regardless
  of Inbox. When manual OFF and unread count >0, animate; when all notices
  are read/dismissed, PB7 stays off. No second LED writer exists.

## Opt-in behavior

New builder env `K6_INBOX_LED_BREATHE=1` requires
`K6_NATIVE_INBOX=1`; source edits and `--cfg k6_inbox_led_breathe`
exist only in the generated/pinned Aura checkout and an opt-in lab image.
The unchanged standard and original Inbox serial build scripts do not
select this flag. No change to the SPI layout, KUL2, API27 resident ABI,
serial test command or Inbox queue.

Pulse generation is **cooperative** with the preexisting firmware's
**10 ms foreground idle delay**. Ten roughly 1 ms PWM periods are
emitted only while unread, using existing SysTick delay primitives:
quadratic 2-second rise and 2-second fall over 4 seconds, quantized into
50 ms envelope steps, with high pulse at most **200 µs per 1000 µs**
(~20% peak duty cycle). Normal manual full brightness is unchanged.
The pattern pauses during other foreground work and may visibly stutter
during blocking modules/serial requests; it is **not a continuous
timer-backed 1 kHz waveform**. No TIM17, TIM14 IRQ, DMA1 channel,
NVIC remapping, extra timer peripheral, or RF control path is claimed.
The 10 ms idle delay is retained (using PWM divisions instead).

Time base is the existing TIM14 counter read; a long stall exceeding
one TIM14 counter wrap can cause phase discontinuity, not GPIO or RF
resource consumption. The flashlight is left OFF between idle bursts,
unless the user has turned it manually ON. The unread value is the
read-only value from the preexisting single C resident queue
(`k6_shared_vfo_unread()`); no additional queue.

## Build and measured linked layout

- Rebuild: `sh tools/k6_inbox_led_breathe_build.sh`.
- Image: `.local/inbox-led-breathe/flux-inbox-led-breathe.bin`
- SHA256: `01ce4fb1f08741db12a201dd4bf9fc7af1a465df6d88dab5897a57d276914dde`
- Build ID: `2c15506345181078`.
- Size: **121,756 B / 122,880 B**, **1,124 B flash free**.
- RAM0: **352 B free**, module arena **11,776 B**,
  main stack reservation **5,240 B**, API27 resident **976 B**
  (single owner), 6 linked API27 callbacks.
- Keeps the previous diagnostic image's same feature compromises:
  native Inbox, serial test, live screenshots/keys, Designer/Scan,
  FSK RX service, but optional FSK configuration controls and raster
  boot splash disabled. Sotto remains out of scope.
- Flash, RAM and linked ABI build gate passed; **512-byte flash
  margin** is still honored.

## Verification

- `tools/k6_inbox_led_breathe_fullboard.py` exercises real compiled
  Cortex-M0 firmware against virtual UART and GPIOB BSRR/BRR:
  starts with no unread notice/LED off, creates a serial notification,
  sees hundreds of PB7 on/off transitions, tests manual flashlight
  override through the normal SIDE1 key action, turns manual light off
  and confirms breathing returns. No virtual RF TX or SPI writes.
  Evidence `.local/inbox-led-breathe/fullboard-led.json`.
- The existing virtual serial Inbox lifecycle also passed on the new
  image: create/dedup, remote MENU/# denial, local ACK/dismiss,
  no virtual SPI or TX. Evidence
  `.local/inbox-led-breathe/fullboard-serial.json`.
- Focused source, unit and builder tests include 4-second envelope,
  20% maximum, conditional build guard, physical pin separation.
- The complete native Inbox exact-image audit includes local Inbox
  event behavior, API27 workloads, virtual KUL2 lifecycle and hotkeys:
  `.local/inbox-led-breathe/exact-image-audit.json`.

## Physical acceptance (pending)

On next explicitly authorized flash, verify the new build ID and
SPI/library preservation first. Then inject `SERIAL TEST 1` in standby:
watch the white flashlight breathe, turn manual LIGHT on (steady
white), turn it off (breathing resumes), physically acknowledge MENU
(no more breathing), and use physical # to dismiss. Verify the LCD PF7
backlight and red TX LED are unaffected; avoid actual TX for this
LED-only test. Check that the light remains OFF with an empty Inbox
after reboot. The *VFO unread badge* previously remained invisible
on physical hardware and is a separate UI issue.

This document does NOT claim real hardware PWM frequency/brightness
measurement or flash success for the new image.
