# K6 software emulator

## Goal

Run the same ARM firmware image built for the KD32F328, then provide a virtual K6 around it:
keypad events in, display and serial output out, and deterministic models for persistent flash
and the FD6818B radio chip. This is separate from the existing K6 module and signal emulators,
which execute individual modules or DSP paths but do not boot Aura.

## Current milestone: execute the real image

The prototype boots the current Aura/Blowfang image from its reset vector under a Cortex-M0 engine
and has been run through early initialization into the application loop. It models enough polled
peripheral behavior for that path to progress and reports MMIO addresses that still use generic
register storage/default reads. This is evidence that the image executes; it is not yet evidence
that the whole radio behaves correctly.

The live runner has been exercised with a local radio SPI backup and the VFO module overlaid in
virtual slot 30. This confirms the bundle can be signed and exposed to the firmware's library scan;
module execution and UI behavior still need interactive comparison. An LLM-oriented debugging
workflow, including machine-readable freeze reports, is documented in
[k6-emulator-llm-debug.md](k6-emulator-llm-debug.md). Next work is to implement interrupt delivery
and improve timing, ADC, RF/audio, and UI behavior in small observable slices.
Save stable access traces as fixtures after comparison; don't bless traces from synthetic defaults
as hardware truth.

The application image starts at `0x08002000`; SRAM is `0x20000000..0x20006000`, with Aura's
application RAM beginning at `0x20001028`. The PAC's KD32F328 SVD is the source for peripheral
register addresses. The checked-in firmware build and linker map are the source for the image,
vector table, and RAM reservations.

The runnable emulator is `sim/k6emu`: it starts the actual raw firmware image under
Unicorn's Cortex-M0 engine, models clock-ready bits, the keypad matrix, polled USART1, SPI1 NOR
flash, SPI2 LCD traffic, timer reads, ADC channel inputs, NVIC enable/pending/priority registers,
and the FD6818B's bit-banged register bus. Timer delays advance virtual time at a coarse
instruction quantum. `--live` opens a Tk window with a live LCD view and keyboard controls. The
emulator does not yet deliver interrupts or model RF/audio behavior. Treat its outputs as a
development model, not as a replacement for radio testing.

## Remote browser workbench

Use `python3 -m sim.k6ide` for the existing browser workbench. It defaults to
`0.0.0.0:5056`, so it can be followed from another device at
`http://<host-LAN-IP>:5056`. It has no login or token and is intended for the trusted home LAN;
do not expose it to the public internet. Keep this workbench synchronized with changes to the
simulator and app UI.

Use `--spi-image sim/k6emu/runs/k6-spi.bin` to persist virtual SPI between restarts. That ignored
local file can contain calibration data, so do not add it to Git. The workbench does not open the
radio programming cable; emulator execution remains separate from hardware and RF validation.

## Test a library module

`--module-bundle` signs each selected module with the same key used by the firmware and places the
result in the virtual SPI library at its assigned slot. The input bundle files are not modified,
and the physical radio is never contacted. Use an SPI backup as the base so settings and fonts are
present, then overlay a new or changed module:

```sh
python3 -m sim.k6emu \
  firmware/k6-aura/out-fd6818b/flux-fd6818b.bin \
  --live \
  --spi-flash $HOME/flux-backups/k6-spiflash-emulator.bin \
  --module-bundle firmware/k6-aura/out-fd6818b/vfo-module-bundle \
  --module-slots 30 \
  --key-file $HOME/.config/flux/k6-mod.key
```

Press `M` or Enter to open the module list, navigate to the module, then press Enter to run it.
`--module-slots` is optional; omitting it overlays every module in the bundle. For a different
module, point `--module-bundle` at the release bundle containing it and select its manifest slot.
The key stays on this machine. Any external flash writes by the simulated firmware affect only its
in-memory copy unless `--save-spi` is explicitly supplied.

Install and start the emulator with the current keyed Aura/Blowfang image (from the repository
root):

```sh
python3 -m pip install -r sim/k6emu/requirements.txt
python3 -m sim.k6emu \
  firmware/k6-aura/out-fd6818b/flux-fd6818b.bin \
  --live \
  --spi-flash $HOME/flux-backups/k6-spiflash-emulator.bin \
  --adc 0=2048 --adc 1=3000 \
  --lcd-trace /tmp/k6-lcd.jsonl
python3 -m sim.k6emu.lcd /tmp/k6-lcd.jsonl -o /tmp/k6-screen.svg
```

In the live window, use digits, `*`, and `#` for keypad keys; `M` or Enter for Menu; Escape for
Exit; arrow keys for Up/Down; `V` for V/M; `A` for A/B; `B` for Band; F1/F2 for side keys; and hold
Space to press PTT. Close the window to stop and print the emulator summary. For repeatable runs,
`--key-event` schedules keypad presses/releases and `--gpio-event` drives a GPIO (for example,
`1000:A:10:low` presses PTT and `1500:A:10:high` releases it). These actions exercise firmware
state only; RF output and received audio are not simulated yet. `--adc 0=RAW` sets VOX/mic channel
0, and `--adc 1=RAW` sets battery channel 1 (raw values are 0..4095; defaults are 2048). Without
an SPI backup, external flash starts erased (`0xFF`); settings, font data, and factory calibration
will therefore be synthetic. Headless runs still write an SVG LCD snapshot after execution.

## Models and evidence

- MCU instruction execution and exception behavior: Cortex-M0 engine.
- MCU peripherals: KD32F328 register models, progressing from boot-critical RCC/FLASH/GPIO and
  USART to DMA, timers, SPI/I2C, ADC, and interrupt behavior as the firmware reaches them.
- Screen and keypad: virtual display plus timestamped key events.
- SPI flash: an image-backed 2 MB model, seeded from a radio backup when available; keep a
  user's calibration backup outside Git.
- FD6818B: begin with deterministic register and FIFO behavior from firmware drivers and
  captured traces; label unmeasured RF behavior as a model rather than hardware equivalence.

The existing module harnesses in `tests/` and `tests/k6_live_emu.py` remain useful lower-level
fixtures. They are not proof that the complete Aura application boots in an emulated board.

## Capture needed

An external SPI-flash backup gives the emulator the radio's persistent layout and calibration
bytes. Capture it read-only after the radio is back at its normal Aura screen or Blowfang
EXPLORE/arena screen:

```sh
mkdir -p $HOME/flux-backups
python3 tools/k6_install.py \
  --port /dev/ttyUSB0 backup \
  -o $HOME/flux-backups/k6-spiflash-emulator.bin
```

The backup command only reads the radio's external SPI flash; it does not reflash firmware. First
get the radio back to its normal running screen (remove/reseat the battery if it is still stuck in
a cable session), connect the cable, and substitute the current `/dev/ttyUSB*` path if it differs.
The file contains factory calibration. Keep it local and do not commit or share it. No `--key-file`
is needed for this backup.

### Multi-device display lab

Open `/display-lab` in the browser workbench to compare the portable C renderer
across five monochrome, grayscale and color display profiles. It needs a host C
compiler (`cc`) and does not execute firmware on the synthetic profiles or
interact with the virtual K6 board. See [multi-device architecture](flux-multidevice.md).
