"""Apply the offline-only resident allocation/battery hook to a copied Aura tree."""
from pathlib import Path
import argparse
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def apply(work: Path):
    work=work.resolve()
    # Never patch the normal build tree; caller must supply an isolated copy.
    if work.name != 'aura-resident-probe-copy':
        # Allow only an explicit external copy instead of the canonical path.
        raise ValueError('use a separate copied Aura tree outside the normal build directory')
    p=work/'src/main.rs'
    s=p.read_text()
    if 'k6_shared_probe_init' in s:raise ValueError('already patched')
    a='\n    let mut scheduler = scheduler::Scheduler::new();'
    b='            app.poll_battery();'
    if s.count(a)!=1 or s.count(b)!=1:raise ValueError('unexpected source anchors')
    s=s.replace(a,'''\n    extern "C" {
        fn k6_shared_probe_init() -> i32;
        fn k6_shared_probe_battery(bars: u32) -> i32;
    }
    let shared_probe_ready = unsafe { k6_shared_probe_init() == 0 };
'''+a)
    s=s.replace(b,b+'''
            if shared_probe_ready && unsafe { k6_shared_probe_battery(u32::from(app.battery_bars())) } == 1 {
                dln!(dbg, "K6 SHARED PROBE LOW BATTERY");
            }''')
    obj=work/'lib/k6_shared_resident_probe.o'
    subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb',
                    '-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections',
                    '-I',str(ROOT/'c/k6/mod'),'-c',
                    str(ROOT/'c/k6/mod/k6_shared_resident_probe.c'),'-o',str(obj)],check=True)
    subprocess.run(['llvm-ar','r',str(work/'lib/libsotto_k6.a'),str(obj)],check=True)
    p.write_text(s)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('copy',type=Path)
    apply(p.parse_args().copy)
