from itertools import islice
from sim.k6emu.if_resample import held_gpio_samples
from sim.k6emu.rx_dma import MEASURED_FREE_RUNNING_HZ


def test_real_clock_rate_is_independent_of_gpio_waveform():
    src = [0, 1, 0, 1, 0, 1]
    actual = list(held_gpio_samples(src, 85800, MEASURED_FREE_RUNNING_HZ))
    assert len(actual) > len(src) * 60
    assert actual[:60] == [0] * 60
    assert actual[70] == 1


def test_emulator_mode_api_available():
    import inspect
    from sim.k6emu.__main__ import K6Board
    assert 'dma_mode' in inspect.signature(K6Board.attach_rx_bits).parameters


def test_board_dma_mmio_writes_reach_the_same_device_as_reads(tmp_path):
    """A real Cortex-M0 store must configure the same DMA model it polls."""
    import struct
    import pytest
    pytest.importorskip('unicorn')
    from sim.k6emu.__main__ import K6Board, APP_BASE, RAM_BASE
    from sim.k6emu.rx_dma import DMA_BASE, GPIOB_IDR
    image=tmp_path/'board.bin'
    # Minimal reset vector and Thumb program: STR r1,[r0]; B .
    image.write_bytes(struct.pack('<IIHH',RAM_BASE+0x5ff0,APP_BASE+9,0x6001,0xe7fe))
    board=K6Board(image,collect_mmio=False)
    board.attach_rx_bits([0,1,1,0],sample_rate=96_000_000)
    a=board.arm
    for offset,value in ((0x10,GPIOB_IDR),(0x14,RAM_BASE+0x100),
                         (0x0c,4),(0x08,1|(1<<7))):
        board.uc.reg_write(a.UC_ARM_REG_R0,DMA_BASE+offset)
        board.uc.reg_write(a.UC_ARM_REG_R1,value)
        board.uc.emu_start(APP_BASE+9,0,count=1)
    assert board._read(board.uc,0x0c,4,DMA_BASE)==4
    board.rx_dma.advance(4)
    assert board._read(board.uc,0x0c,4,DMA_BASE)==0
    assert board._read(board.uc,0,4,DMA_BASE)&2
    assert bytes(board.uc.mem_read(RAM_BASE+0x100,4))==bytes([0,2,2,0])
    assert board.rx_dma.transfers==4
