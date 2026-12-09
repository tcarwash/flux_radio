"""Original FD6818 factory NOR -> Flux KUL2 migration, purely emulated.

Never connects to the physical K6. On first boot only the two KUL2
4 KiB directory sectors may change; a second boot is strictly read-only;
corrupt old directory magic blocks automatic reformatting.
"""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
IMAGE=ROOT/'firmware/k6-aura/out-fd6818/profiles/base-scan-designer/flux-fd6818.bin'
STOCK=Path.home()/'radio-backups/k6-orange-v022/firmware-full-20261208-1852/spi-1.bin'


def boot(image: Path, nor: bytes, chip=0x4819):
    from sim.k6emu.__main__ import K6Board
    with tempfile.TemporaryDirectory(prefix='flux-fd6818-') as directory:
        flash=Path(directory)/'nor.bin'
        flash.write_bytes(nor)
        board=K6Board(image,spi_image=flash,collect_mmio=False)
        board.fd_regs[0]=chip
        commands=[]
        wrapped=board._flash_transfer
        def track(value):
            if board.flash_command is None:
                commands.append(value)
            return wrapped(value)
        board._flash_transfer=track
        with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())):
            board.run(3_500_000)
        assert board.fault is None
        return bytes(board.flash_data), commands, bytes(board.uart_tx), board


def test_stock_to_flux_store_only_migrates_kul2_directory_on_first_boot():
    if not IMAGE.is_file() or not STOCK.is_file():
        pytest.skip('requires compiled original-chip image and private factory NOR dump')
    original=STOCK.read_bytes()
    assert len(original)==2*1024*1024
    first,cmd,uart,b=boot(IMAGE,original)
    changed={p for p in range(0,len(first),4096)
             if original[p:p+4096]!=first[p:p+4096]}
    assert changed=={0x110000,0x111000}
    assert first[0x110000:0x110004]==b'KUL2'
    assert b'KUL2 format result=0' in uart
    assert {0x06,0x02,0x20} <= set(cmd)
    assert 0xc7 not in cmd
    assert original[:0x110000]==first[:0x110000]
    assert original[0x112000:]==first[0x112000:]
    assert not any(addr==0x30 and val&0x0e for addr,val in b.fd_writes)

    second, cmd, uart, _=boot(IMAGE,first)
    assert second==first
    assert b'KUL2 open=0' in uart
    assert not ({0x06,0x02,0x20,0xc7} & set(cmd))

    corrupt=bytearray(first)
    corrupt[0x110008] ^= 1 # invalidate directory checksum, keep KUL2 magic
    unchanged, cmd, uart, _=boot(IMAGE,bytes(corrupt))
    assert unchanged==bytes(corrupt)
    assert b'KUL2 recovery needed; refusing autoformat' in uart
    assert not ({0x06,0x02,0x20,0xc7} & set(cmd))


def test_wrong_chip_must_not_reformat_factory_nor():
    if not IMAGE.is_file() or not STOCK.is_file():
        pytest.skip('requires compiled original-chip image and private factory NOR dump')
    original=STOCK.read_bytes()
    result,cmd,uart,board=boot(IMAGE,original,chip=0x4829)
    assert result==original
    assert not ({0x06,0x02,0x20,0xc7} & set(cmd))
    assert not board.fd_writes
