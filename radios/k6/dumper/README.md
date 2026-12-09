# K6 first-package diagnostic (experimental)

Target: the factory V0.22 orange-backlit K6 on the spare AIOC.
Its CPS ident and calibration layout match K6. The diagnostic has now
**actually run on the physical radio**: REG00 read 0x4819 three times (FD6818),
NOR JEDEC 20 40 15, and first application page readback is byte-exact.
This is the original-chip K6 variant Jeff documented, not our FD6818B K6.
The exact PCB revision and factory startup page remain unresolved.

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
NOR programming. The hardware results above add physical validation of these
read-only paths, but not full original FD6818 firmware execution.

**Flash/recovery state:** The first 1 KiB of the stock V0.22 application
**has been overwritten**. Its backup is unavailable. The remaining 119 KiB
still contains stock application code and the 8 KiB bootloader was
read back; no mass erase was observed. The stock source is available
for a K6 Plus Open revision, **not a verified exact V0.22 restoration image**.
Do not promise factory restore until page zero is reconstructed.

**Transport:** Full 1 KiB bootloader frames sent in a single unpaced
write failed with E1 over the spare AIOC even with a correct CRC and
declared count up to 113. Split into 32-byte writes with 0.5 ms delay
per chunk: the identical image was ACKed and executed. See the
SHA/port-guarded `tools/k6_boot_paced.py` (dry-run by default) and
`tests/test_k6_boot_paced.py`. Keep future AIOC flashing paced.

Two 128 KiB MCU reads and two 2 MiB SPI reads completed and agreed
byte-for-byte with verified CRCs. Factory firmware + SPI NOR capture is private under
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852`;
`tools/k6_orange_dump.py` provides CRC and address-validated two-pass
read-only recovery. The separate UV-21 and original K6 are
not targets of this experiment. Do not put proprietary dumps in git.
