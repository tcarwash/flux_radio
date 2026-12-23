# install.py ssb_usb_tables.h|ssb_usb_tables_4819.h: put SSB USB (real PTT, nothing keys here) in slot 29
import os,sys; from pathlib import Path; from types import SimpleNamespace
W=str(Path(__file__).resolve().parents[2]); sys.path[:0]=[W+'/tools',W]
from k6_install import Serials
from k6_live import LiveLink,open_port,serial_lock
from k6_tx27b_idle_bench import bench_lock
from modem import k6mod
P=os.environ['K6_PORT']   # /dev/serial/by-id/... of the radio's AIOC cable
code,entry=k6mod.build(W+'/c/k6/mod/ssb_usb.c',cflags=k6mod.CFLAGS+[f'-DSL_TABLES="{sys.argv[1]}"',f'-I{W}/c/k6/mod'])
with bench_lock(), serial_lock(P,operation='SSB install'):
    with open_port(SimpleNamespace(port=P)) as port:
        link,serials=LiveLink(port),Serials()
        if 29 in link.library_directory():
            serials.advance_after(link.serial_watermark()); link.mutate_library(k6mod.image(b'K6ERASE',0,serials.next(),None,level=1,lib=29,remove=True))
        serials.advance_after(link.serial_watermark()); link.mutate_library(k6mod.image(code,entry,serials.next(),None,level=7,lib=29))
        s=link.status(); print('installed',len(code),sorted(link.library_directory()),'tx',s['transmitting'],s['vfos'][0])
