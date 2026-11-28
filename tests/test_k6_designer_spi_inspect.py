"""Cortex-M0, packed KUL2 Designer SPI inspector: read-only and no TX."""
from pathlib import Path
import hashlib
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools"),str(ROOT/"tests")]
from modem import k6mod
from test_k6_i2s import START,need_clang,run,FL_LO,FL_READ_HI
from k6_theme_package import pack
from k6_user_store_migrate import compact,BASE,END,DIR_BYTES

SRC=ROOT/"c/k6/mod/designer_spi_inspect.c"


def flash_for(entries):
    memory=bytearray(b"\xff"*(FL_READ_HI-FL_LO))
    data,_=compact(entries)
    memory[BASE-FL_LO:END-FL_LO]=data
    return {"mem":memory,"progs":0,"erases":0,"refused":0}


def play(flash,keys="UX"):
    code,entry=k6mod.build(str(SRC))
    assert entry==16 and 4000<len(code)<6000
    lcd,tx={},{}
    taps=[(900000+i*500000,1050000+i*500000,k)for i,k in enumerate(keys)]
    ret,said,regs,writes=run({**START,0x47:0x6140},code=(code,entry),
                              level=6,flash=flash,lcd=lcd,tx=tx,
                              keys=[(a,b)for a,b,_ in taps],
                              keypad=taps,count=160_000_000,
                              spare=6500,paint=True)
    return ret,said,lcd,tx


@need_clang
def test_kul2_theme_validator_from_spi_is_read_only():
    theme=pack("custom-11-0000000000000000",name="My K6 Theme")
    flash=flash_for({31:theme})
    before=hashlib.sha256(flash["mem"]).digest()
    ret,said,lcd,tx=play(flash)
    assert ret==0
    assert any("DESIGNER SPI READONLY" in f["text"][0] for f in lcd["frames"])
    assert any("SLOT 31 VALID" in f["text"][1] for f in lcd["frames"])
    assert any("NAME My K6 Theme" in f["text"][4] for f in lcd["frames"])
    assert any("LAYERS" in f["text"][3] for f in lcd["frames"])
    assert not tx.get("log") and not tx.get("w")
    assert flash["progs"]==flash["erases"]==flash["refused"]==0
    assert hashlib.sha256(flash["mem"]).digest()==before
    assert lcd["st"]["stack"]<6500


@need_clang
def test_bad_theme_is_rejected_without_erasing_or_transmitting():
    theme=bytearray(pack("custom-11-0000000000000000",name="My K6 Theme"))
    theme[20]^=0x11  # intact KUL2 directory, corrupted theme CRC
    flash=flash_for({31:bytes(theme)})
    before=bytes(flash["mem"])
    ret,said,lcd,tx=play(flash)
    assert ret==0
    assert any("SLOT 31 INVALID" in f["text"][1] for f in lcd["frames"])
    assert not any("SLOT 31 VALID" in f["text"][1] for f in lcd["frames"])
    assert not tx.get("log") and not tx.get("w")
    assert flash["progs"]==flash["erases"]==flash["refused"]==0
    assert bytes(flash["mem"])==before


@need_clang
def test_corrupt_kul2_directory_is_denied():
    flash=flash_for({31:pack("custom-11-0000000000000000")})
    mem=flash["mem"]
    for ofs in (0,4096):
        at=BASE-FL_LO+ofs+12
        mem[at]^=0x01 # bad inverse generation in both copies
    ret,said,lcd,tx=play(flash,keys="")
    assert ret==-5
    assert any("BAD KUL2 DIRECTORY" in f["text"][1] for f in lcd["frames"])
    assert flash["progs"]==flash["erases"]==0
    assert not tx.get("log") and not tx.get("w")

@need_clang
def test_one_valid_backup_directory_recovers_without_writes():
    theme=pack("custom-11-0000000000000000",name="Backup OK")
    flash=flash_for({31:theme})
    mem=flash["mem"]
    # The higher-generation copy (sector 1) is invalid; the earlier
    # complete directory (sector 0) must still authorize the same theme.
    mem[BASE-FL_LO+4096+12]^=1
    before=bytes(mem)
    ret,said,lcd,tx=play(flash)
    assert ret==0
    assert any("SLOT 31 VALID" in f["text"][1] for f in lcd["frames"])
    assert any("NAME Backup OK" in f["text"][4] for f in lcd["frames"])
    assert flash["progs"]==flash["erases"]==0
    assert bytes(mem)==before
    assert not tx.get("log") and not tx.get("w")


@need_clang
def test_legacy_fixed_slot_theme_can_be_inspected_read_only():
    theme=pack("custom-11-0000000000000000",name="Legacy Theme")
    flash={"mem":bytearray(b"\xff"*(FL_READ_HI-FL_LO))}
    offset=BASE-FL_LO+31*16384
    flash["mem"][offset:offset+len(theme)]=theme
    before=hashlib.sha256(flash["mem"]).digest()
    ret,said,lcd,tx=play(flash)
    assert ret==0
    assert any("SLOT 31 VALID" in f["text"][1] for f in lcd["frames"])
    assert any("NAME Legacy Theme" in f["text"][4] for f in lcd["frames"])
    assert hashlib.sha256(flash["mem"]).digest()==before
    assert flash["progs"]==flash["erases"]==0
    assert not tx.get("log") and not tx.get("w")


@need_clang
def test_overlapping_kul2_allocation_is_not_accepted():
    import struct,zlib
    theme=pack("custom-11-0000000000000000")
    flash=flash_for({31:theme})
    mem=flash["mem"]
    for sector in (0,4096):
        at=BASE-FL_LO+sector
        directory=bytearray(mem[at:at+DIR_BYTES])
        # Introduce id 30 as another occupant of id 31's exact sector.
        directory[16+30*4:16+31*4]=directory[16+31*4:16+32*4]
        struct.pack_into("<I",directory,8,zlib.crc32(directory[12:]))
        mem[at:at+DIR_BYTES]=directory
    before=bytes(mem)
    ret,said,lcd,tx=play(flash,keys="")
    assert ret==-5
    assert any("BAD KUL2 DIRECTORY" in f["text"][1] for f in lcd["frames"])
    assert mem==before
    assert flash["progs"]==flash["erases"]==0
    assert not tx.get("log") and not tx.get("w")

@need_clang
def test_lean_flux_host_denies_user_library_spans():
    """The actual compact lean+blowfang host refuses ordinary <0x190000 reads.

    The module reports missing read capability; it must not misdiagnose the
    KUL2 directory, attempt SPI writes, transmit, or fall back to raw memory.
    """
    theme=pack("custom-11-0000000000000000",name="Private Theme")
    flash=flash_for({31:theme})
    flash["read_min"]=0x190000
    before=hashlib.sha256(flash["mem"]).digest()
    ret,said,lcd,tx=play(flash,keys="")
    assert ret==-6
    assert any("SPI LIBRARY DENIED" in f["text"][1] for f in lcd["frames"])
    assert not any("SLOT 31 VALID" in f["text"][1] for f in lcd["frames"])
    assert not tx.get("log") and not tx.get("w")
    assert flash["progs"]==flash["erases"]==0
    assert hashlib.sha256(flash["mem"]).digest()==before
