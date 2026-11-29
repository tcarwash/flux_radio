# Physical K6 TIM3 Inbox white flashlight PWM flash (2026-11-29)

## Result

**Experimental hardware-PWM diagnostic image flashed successfully**, and physical RX boot, live build ID, calibration and packed-library integrity, and serial notification injection all verified. The **actual visible LED breathing waveform has not yet been assessed by the operator**. This report does not claim the KD32's PB7 AF10 pin routing or smooth optical brightness has been physically confirmed.

The radio was left on its **VFO screen**, **idle RX and PTT off**, with an unread RAM-only **SERIAL TEST 1** notification intended to enable the new white LED breathing. The bench lock was released on completion.

## Exact image

- Source: isolated worktree branch `fix/module-hotkeys-20261129`, commit `59306d9f`.
- Image: `.local/inbox-tim3-pwm/flux-inbox-tim3-pwm.bin`.
- SHA256: `b01eb6ec870a97dc75d6ef411ea75a0fc0ccfbc1403852db0c1253081260c91a`.
- Size 121,908 B out of 122,880 B (972 B free).
- Build ID **`81bab9935f46236f`**.
- Prior physically running firmware: **`2c15506345181078`** with choppy cooperative GPIO PB7 breathing.
- Exact-image five-suite audit passed, 46 focused tests passed and one skipped; compiled Cortex-M0 TIM3 ownership/AF10/CCR4/manual LIGHT/ACK and serial Inbox tests passed (emulator only).
- White flashlight pin **PB7**. New image selects **TIM3_CH4 AF10** continuous 1 kHz PWM, max 20% duty with a four-second quadratic envelope. The LCD backlight (PF7) and RF LEDs are separate. The prior 10 ms idle-only software PWM is disabled.

## Flash and validation

1. USB port `/dev/ttyUSB0` on `tyler-ldesktop`. Initial live status showed `standby_idle=false`, `transmitting=false`, battery 7.83 V. The LCD screenshot displayed empty `INBOX 0/0`, not a module or TX.
2. Sent two non-PTT virtual EXIT keys to return to VFO. Confirmed `standby_idle=true`, `transmitting=false`, 7.82 V. Installer status showed old build `2c15506345181078` and all 20 KUL2 objects.
3. Acquired cooperative bench lock `~/.cache/flux/bench.lock` nonblocking; held throughout snapshots, flash, serial notification and protected readback.
4. Fresh preflash serial read-only snapshots:
   - Calibration `0xF000..0xFFFF`, 4,096 B, SHA256 `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4`.
   - Packed library `0x110000..0x18FFFF`, 524,288 B, SHA256 `b30264cf776ef5f7f8db86896ef31ef134dc898f672f55de669be17997167ead`.
5. Flash:
   `python3 tools/k6_install.py --port /dev/ttyUSB0 flash .local/inbox-tim3-pwm/flux-inbox-tim3-pwm.bin`.
   Existing live serial session negotiated bootloader UPDATE, wrote all **120/120 KiB**; reported **flashed; radio restarts**, exit code **0**. No power cycle needed.
6. Postflash live status: booted and responsive, standby idle true, transmitting false, battery **7.83 V**, VFO A **446 MHz USB**, B **446 MHz FM**, master A.
7. Postflash installer status: exact live build ID **`81bab9935f46236f`**, storage protocol 5, all 20 objects with identical KUL2 usage: 253,952 B allocated; 262,144 B free; 20,872 B padding; 233,080 B payload.
8. Serial readback of both protected regions exactly matched the respective *fresh preflash snapshots* **byte-for-byte**.
9. `LiveLink.inbox_test(1)` returned `created`, message `SERIAL TEST 1`, `ram_only=true`, `transmits=false`, `spi_writes=false`. Immediate repeat returned `duplicate`.
10. Captured screenshots of VFO before/after the unread notice: **unchanged**. The VFO unread badge remains a separate open issue.
11. Final live state: standby idle true, transmitting false, battery 7.83 V. Released bench lock explicitly and exited shell.

All snapshots/screenshots/logs are in Git-ignored local directory `.local/inbox-tim3-pwm/`:
- `physical-preflight-screen.bin` (PNG despite extension)
- `physical-preflash-status.json`
- `physical-preflash-calibration.bin` (PRIVATE calibration bytes)
- `physical-preflash-packed-library.bin` (PRIVATE user library bytes)
- `physical-flash.log`
- `physical-postflash-status.json`
- `physical-postflash-inventory.log`
- `physical-vfo-before-notice.bin`, `physical-vfo-after-notice.bin`
- `physical-after-notice-status.json`

Do not commit or publish private binary snapshots.

## Next physical acceptance

With the unread `SERIAL TEST 1` notice, the white flashlight should gently breathe through a 4-second rise/fall at 20%-peak duty. **Ask the operator to confirm the white LED is not stuck dark and the breathing is visibly smoother than the previous software PWM.** Then try the assigned manual LIGHT key (steady full brightness should override; turning it off resumes breathing), and physical Inbox MENU ACK (breathing should stop). No real RF transmission, real PB7 waveform measurement, module TIM3 coexistence, or physical LED override testing has yet been done.

If PB7 hardware PWM does not appear on the KD32, the known previous image is available as `.local/inbox-led-breathe/flux-inbox-led-breathe.bin` with build `2c15506345181078`, and the radio can be reverted through stock UPDATE rather than blindly modifying alternate functions.
