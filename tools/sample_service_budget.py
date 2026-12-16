#!/usr/bin/env python3
"""Independent experimental object-size / reference pack-headroom report.
Not a final linked firmware size or module fit guarantee. Offline only.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILES={
 "sample_service":"c/common/sample_service.c",
 "sample_capture":"c/common/sample_capture.c",
 "sample_targets":"c/common/sample_targets.c",
 "gp0_rx_stage":"c/k6/gp0_rx_stage.c",
 "sample_rx_resources":"c/k6/sample_rx_resources.c",
 "gp0_rx_pcm":"c/k6/gp0_rx_pcm.c",
 "sample_rx_mmio":"c/k6/sample_rx_mmio.c",
 "sample_rx_backend":"c/k6/sample_rx_backend.c",
 "sample_rx_target_bind":"c/k6/sample_rx_target_bind.c",
}
sys.path.insert(0,str(ROOT/"tools"))
from k6_flash_estimate import estimate
from k6_feature_packs import resolve

def measure():
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp)
        components=[]
        for name,rel in FILES.items():
            out=tmp/(name+".o")
            subprocess.run([
                "clang","--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb","-Oz",
                "-ffreestanding","-fno-builtin","-Wall","-Wextra","-Werror",
                "-I",str(ROOT/"c/common"),"-I",str(ROOT/"c/k6"),
                "-c",str(ROOT/rel),"-o",str(out)
            ],check=True,stdout=subprocess.DEVNULL)
            text=subprocess.check_output(["llvm-size",str(out)],text=True).splitlines()[1]
            cols=text.split()
            components.append({"name":name,"source":rel,"object_text_bytes":int(cols[0]),
                               "object_data_bytes":int(cols[1]),"object_bss_bytes":int(cols[2])})
        layout=tmp/"layout.c"
        layout.write_text('''#include "sample_rx_backend.h"
char grb_state[sizeof(grb_backend)];
char fsc_state[sizeof(fsc_capture)];
char dma_ring[GRX_RING];
char pcm_queue[FSS_MAX_BLOCKS*FSS_MAX_FRAMES*sizeof(int16_t)];
char staging_scratch[FSS_MAX_FRAMES*sizeof(int16_t)];
''')
        obj=tmp/"layout.o"
        subprocess.run(["clang","--target=arm-none-eabi","-mcpu=cortex-m0","-mthumb",
                        "-Oz","-ffreestanding","-I",str(ROOT/"c/common"),
                        "-I",str(ROOT/"c/k6"),"-c",str(layout),"-o",str(obj)],check=True)
        layout_sizes={}
        for line in subprocess.check_output(["llvm-nm","-S",str(obj)],text=True).splitlines():
            cols=line.split()
            if len(cols)==4 and cols[-1] in {"grb_state","fsc_state","dma_ring","pcm_queue","staging_scratch"}:
                layout_sizes[cols[-1]]=int(cols[1],16)
        assert len(layout_sizes)==5,layout_sizes
    code=sum(x["object_text_bytes"] for x in components)
    spec=json.loads((ROOT/"config/k6-feature-packs.json").read_text())
    profiles=[]
    for packs,iq in [(["base","data"],False),
                     (["base","scan","designer","data"],False),
                     (["base","scan","designer","data"],True)]:
        p=resolve(spec,packs);p["iq"]=iq
        e=estimate(p)
        profiles.append({"packs":packs,"iq":iq,
                         "reference_used_bytes":e["used"],
                         "reference_headroom_bytes":e["remaining"],
                         "reference_measured":e["measured_profile"],
                         "object_text_sum_bytes":code,
                         "hypothetical_headroom_if_fully_resident":e["remaining"]-code,
                         "hypothetical_with_512B_safety":e["remaining"]-code-512})
    # These other target snapshots come from existing independent physical/
    # emulator ledgers and are not current linked service builds.
    other_targets=[
       {"board":"orange FD6818 K6","source":"docs/flux-three-target-parity-20261211.md",
        "reference_image_bytes":114512,"reference_ceiling_bytes":122880,
        "reference_headroom_bytes":8368,
        "note":"RX-only original-chip four-pack; same CPU family but no service linked/qualified"},
       {"board":"UV-21 v4","source":"docs/flux-three-target-parity-20261211.md",
        "reference_image_bytes":44052,"reference_ceiling_bytes":61440,
        "reference_headroom_bytes":17388,
        "note":"Different MCU/ABI. ARM M0 object bytes cannot be used as UV-21 linked delta; on-MCU RX AF unavailable."}
    ]
    return {"scope":"offline clang -Oz Cortex-M0 objects, NOT firmware linked delta",
            "notes":"No host vector remap implementation, modem API bridge, full linker/LTO or buffer allocation fit. All allocations must be declared and reserved by the host.",
            "components":components,"object_text_sum_bytes":code,
            "state_and_buffer_bytes":layout_sizes,
            "state_and_buffer_sum_bytes":sum(layout_sizes.values()),
            "reference_profiles":profiles,"other_target_reference_notes":other_targets}

if __name__=="__main__":
    print(json.dumps(measure(),indent=2))
