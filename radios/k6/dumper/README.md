# K6 first-package diagnostic (experimental)

Target: the factory V0.22 orange-backlit K6 on the spare AIOC.
Its CPS ident and calibration layout match K6; MCU and RF chip are not
directly verified. No physical diagnostic flash has been performed.

Build: `make -C radios/k6/dumper`. Cortex-M0, application origin 0x08002000,
initial MSP 0x20004028, one 1024-byte transfer package maximum, based on
the known KD32F328 Aura board. UART and power latch are inherited from
the bootloader. All interrupts are masked. Unlike UV-21, K6 uses an 8 KiB
bootloader and PA2 SPI NOR CS. It is not safe to use the UV-21 flasher's
image-address checks for this target.

Commands (115200 baud, binary frames compatible with the upstream dump
framing: A5 5A, type, LE u32 address, LE u16 length, payload, BE CRC16-XMODEM):
* T: banner B and JEDEC J, also sent at boot.
* I: RF register zero ID in I frame address; no writes to the chip.
* F: 128 KiB internal flash (bootloader plus application, including dumper).
* S: 2 MiB external NOR only if the JEDEC capacity byte is 0x15 and
  manufacturer byte is neither 0 nor FF.
* E: zero-length terminator with requested ASCII command as address.

Only NOR opcodes AB (wake), 9F (ID) and 03 (read) are sent. There is no
flash programming or RF transmit routine. The emulator checks ID 4819
and 4829, internal and external flash payloads, CRC and no RF writes /
NOR programming. This is not physical validation.

Risk: writing even one package destroys at least the first 1 KiB of
factory application. The bootloader's actual erase granularity on this
V0.22 unit has not been verified. The stock source is available for a
K6 Plus Open revision, not a verified exact V0.22 restoration image.
Do not claim factory recovery. Reconfirm owner authorization to accept
that risk and verify the exact stable port before a physical flash.
Keep all stock dumps private and out of git. The separate UV-21 and
original K6 are not targets of this experiment.
