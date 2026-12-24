# Sotto voice transmit in the everyday K6 firmware

Before this, sotto transmit ran only in a lab firmware without the normal menus. The `sotto-tx` feature pack
puts it next to base, scan, designer, data and ssb on both K6 chips. **It has run on simulated radios only.**

## Using it

MODE steps FM, AM, USB, CW, CWF, **SOTTO** while the SOTTO module is installed, and skips it otherwise. Hold PTT
and talk at the green light; the screen, frequency, power and time-out follow the VFO, as for USB. An over is at
most 116 s. It goes out as sotto 1200 voice in 4800 baud FSK packets. **The K6 cannot play received sotto.**

## Build

    python3 tools/k6.py build base scan designer data ssb sotto-tx --tx-profile fcc --output .local/sotto
    python3 tools/k6.py build ... --target fd6818        # the Orange K6 (chip 0x4819)

A bench K6 that needs crystal correction also wants `K6_XTAL_TRIM` (docs/ssb-frequency-20261223.md).

| 2026-12-24 builds, limit 122,880 B | firmware |
| --- | --- |
| FD6818B | 122,364 B |
| FD6818 (Orange) | 122,332 B |

The Orange image needed the earlier `orange-fsk` commits to build the Data pack.

## How it fits

The module (`c/k6/mod/sotto_voice.c`, about 10.6 KB) needs no firmware service beyond what live SSB uses, so
the firmware grows only by the SOTTO mode itself. It reads the mic with its own TIM17 interrupt. A module's
scratch memory is too small for the encoder, so it borrows the idle part of the main stack, which the firmware
has just painted, and paints it again before returning. In the simulator its own 1,152 B stack keeps about
340 B unused.

The encoder's codebook and search deck (34,914 B) are three data objects in library slots 13 to 15. The
installer refuses to replace anything there other than older sotto tables.

## Checks

`tests/test_k6_sotto_ptt_sim.py` (set `K6_SIM_SOTTO_PACK` to a built pack) runs the compiled firmware and module:
MODE offers SOTTO only with the module installed; PTT sends packets that decode complete and match the encoder
run on this computer from the same samples; nothing is keyed without the module or the tables, or out of band;
the screen is the same as FM's. `tests/test_k6_sotto_pack.py` covers the pack and the installer.

Not checked: real hardware (mic level, interrupt timing, the signal on the air), the radio's own time-out ending
an over, and reception of these overs by the TH-D74.
