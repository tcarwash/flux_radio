/* K6 stock application begins after the 8 KiB bootloader. */
MEMORY {
  FLASH (rx) : ORIGIN = 0x08002000, LENGTH = 1K
  RAM (rwx) : ORIGIN = 0x20001028, LENGTH = 0x2F00
}
ENTRY(reset)
SECTIONS {
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > FLASH
  .bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM
  /DISCARD/ : { *(.ARM.exidx*) *(.comment) }
}
