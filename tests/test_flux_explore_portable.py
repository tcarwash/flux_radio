"""Replay the common candidate engine without K6-specific storage or spur rules."""
import ctypes as C
from pathlib import Path
import subprocess

import k6_explore as kx

ROOT=Path(__file__).resolve().parents[1]


def test_shared_engine_replay(tmp_path):
    k6=kx.load(str(tmp_path/"k6.so"))
    path=tmp_path/"portable.so"
    subprocess.run(["cc","-O1","-Wall","-Wextra","-Werror","-shared","-fPIC",
                    str(ROOT/"c/common/flux_explore.c"),"-o",str(path)],check=True)
    common=C.CDLL(str(path))
    for name in ("ex_init","ex_known_store","ex_know","ex_over","ex_find",
                 "ex_rank","ex_view","ex_view_n","ex_spur","ex_tone","ex_cw"):
        old=getattr(k6,name)
        new=getattr(common,name)
        new.argtypes=old.argtypes
        new.restype=old.restype
    a,b=(kx.Explorer(lib,16) for lib in (k6,common))
    for e in (a,b):
        e.know(442000000)
        for cycle in range(4):
            for hz,level in ((146940000,-70),(146520000,-82),(442000000,-75),
                             (146975000,-105),(223900000,-80)):
                e.over(hz,cycle*60000,3000,level)
        e.tone(146940000,1000)
        e.cw(146940000,b"TEST/R")
    assert [bytes(c) for c in a.ranked()]==[bytes(c) for c in b.ranked()]
    # K6's measured clock spur must not silently become a portable rule.
    for e in (a,b):
        e.over(144000000,300000,3000,-72)
    assert a.find(144000000).flags & kx.F_SPUR
    assert not b.find(144000000).flags & kx.F_SPUR
    # A portable backend can still supply explicit measured spur evidence.
    b.spur(144000000,-72)
    assert b.find(144000000).flags & kx.F_SPUR
    assert a.find(144000000).score==b.find(144000000).score==-100


def test_portable_core_freestanding(tmp_path):
    for arch,cpu in (("thumbv6m-none-eabi","cortex-m0"),
                     ("thumbv7em-none-eabi","cortex-m4")):
        obj=tmp_path/(cpu+".o")
        subprocess.run(["clang","--target="+arch,"-mcpu="+cpu,"-mthumb","-Oz",
            "-ffreestanding","-fno-builtin","-Wall","-Wextra","-Werror",
            "-c",str(ROOT/"c/common/flux_explore.c"),"-o",str(obj)],check=True)
        assert not subprocess.check_output(["llvm-nm","-u",str(obj)]).strip()
        symbols=subprocess.check_output(["llvm-nm",str(obj)],text=True)
        assert "ex_own_clock" not in symbols and "ex_to_rt" not in symbols
        row=subprocess.check_output(["llvm-size",str(obj)],text=True).splitlines()[1]
        text,data,bss=map(int,row.split()[:3])
        assert text<2800 and data==bss==0
