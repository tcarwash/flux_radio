#!/usr/bin/env python3
"""Synthetic mixed Inbox records through the exact Cortex-M0 LCD/key path.

Records are injected into ephemeral simulated resident RAM solely to test the
native UI: no claims of actual on-air receive, no serial/GPIO/SPI writes.
"""
from __future__ import annotations
import argparse,contextlib,hashlib,json,os,struct,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tools")]
from k6_user_store_migrate import compact,BASE,END
from k6_shared_api27_link_gate import verify

def notice(sequence,source,kind,unread,call,preview):
    text=preview.encode("ascii")
    assert len(text)<=24 and all(32<=c<=126 for c in text)
    assert len(call)<=8 and call==call.upper()
    return struct.pack("<IIIIHBBBB8s24sxx",sequence,0,3_600_000,sequence,
                       source,kind,1,unread,len(text),
                       call.encode("ascii").ljust(8,b"\0"),text.ljust(24,b"\0"))

def exercise(image:Path,elf:Path,outdir:Path):
    from sim.k6emu.__main__ import K6Board
    from PIL import Image
    check=verify(elf,image)
    if not check["allowed"]:raise RuntimeError("link gate refused")
    with tempfile.TemporaryDirectory() as temp:
        bin_copy=Path(temp)/"copy.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(bin_copy)],check=True)
        if image.read_bytes()!=bin_copy.read_bytes():
            raise RuntimeError("ELF/image mismatch")
        nm=subprocess.check_output(["llvm-nm","-S",str(elf)],text=True)
        owner=int(next(line.split()[0] for line in nm.splitlines()
                       if line.split()[-1:] == ["K6_SHARED_RESIDENT"]),16)
        spi=bytearray(b"\xff"*(2*1024*1024))
        spi[0xb000:0xb004]=b"AURA"
        spi[BASE:END]=compact({})[0]
        seed=Path(temp)/"spi.bin";seed.write_bytes(spi)
        with open(os.devnull,"w") as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=seed,
                          adc_inputs={0:0,1:4095},collect_mmio=False)
            def advance(cycles=8_000_000):
                board.run(cycles,2048)
                if board.fault or board.powered_off:
                    raise RuntimeError(f"CPU fault/off: {board.fault}")
            advance(65_000_000)
            box=owner+708
            notes=[
                notice(1,0,2,1,"","LOW BATTERY"),
                notice(2,1,4,1,"K7ABC","CQ TEST 73"),
                notice(3,0x0200,3,0,"","MODEM RX READY"),
                notice(4,0x1234,4,1,"","NO CALL RECEIVED"),
            ]
            assert all(len(b)==56 for b in notes)
            board.uc.mem_write(box+12,bytes((4,3)))
            board.uc.mem_write(box+16,b"".join(notes))
            def tap(key):
                board.press_key(key,True);advance(3_000_000)
                board.press_key(key,False);advance()
            for key in ("MENU","DOWN","DOWN","MENU"):
                tap(key)
            def screen():
                ram,rev=board.screen.snapshot()
                return [[int(bool(ram[y//8][4+(x if rev else 127-x)]
                                  &(1<<(y%8)))) for x in range(128)]
                        for y in range(64)]
            def show(index):
                px=screen()
                data=bytes(v for row in px for v in row)
                png=Image.new("1",(128,64))
                png.putdata([255 if p else 0 for p in data])
                name=outdir/f"inbox-selected-{index}.png"
                png.resize((640,320),Image.Resampling.NEAREST).save(name)
                return dict(index=index,screen_sha256=hashlib.sha256(data).hexdigest(),
                            selected_inverse_pixels=sum(sum(row) for row in px[12+7*index:19+7*index]),
                            header_inverse_pixels=sum(sum(row) for row in px[:11]),
                            png=str(name))
            outdir.mkdir(exist_ok=True,parents=True)
            views=[show(0)]
            for i in range(1,4):
                tap("DOWN")
                views.append(show(i))
            if len({v["screen_sha256"] for v in views})!=4:
                raise RuntimeError("Arrow selection did not redraw the detail/selected row")
            if board.uc.mem_read(box+12,2)!=bytes((4,3)):
                raise RuntimeError("Navigating the Inbox silently ACKed or dismissed")
            tap("MENU") # ACK selected unknown-callsign radio message
            if board.uc.mem_read(box+12,2)!=bytes((4,2)):
                raise RuntimeError("Physical local MENU did not ACK only selected notice")
            after=show(4)
            tap("#") # dismiss selected, clamp cursor onto last item
            if board.uc.mem_read(box+12,2)!=bytes((3,2)):
                raise RuntimeError("Physical # did not dismiss selected notice")
            if board.flash_data!=spi:
                raise RuntimeError("Virtual SPI mutated")
            return dict(passed=True,screen_tests=views,after_ack=after,
                        ack_and_dismiss_on_selected=True,ram_only=True,
                        no_automatic_ack=True,no_spi_writes=True,
                        no_real_radio_or_rf=True,
                        image_sha256=hashlib.sha256(image.read_bytes()).hexdigest())

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path);p.add_argument("elf",type=Path)
    p.add_argument("--outdir",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(exercise(a.image,a.elf,a.outdir),indent=2))
