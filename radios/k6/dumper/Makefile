.PHONY: all clean
all: build/dumper.bin
build:
	mkdir -p build
build/dumper.elf: dumper.c dumper.ld | build
	clang --target=thumbv6m-none-eabi -mcpu=cortex-m0 -mthumb -Oz -ffreestanding -fno-builtin -nostdlib -Wall -Wextra -Werror -fuse-ld=lld -Wl,-T,dumper.ld -o $@ dumper.c
build/dumper.bin: build/dumper.elf
	llvm-objcopy -O binary $< $@
	test "$$(wc -c < $@)" -le 1024
clean:
	rm -rf build
