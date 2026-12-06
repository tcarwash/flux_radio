#!/usr/bin/env python3
"""Offline fail-closed K6 GP0 PGA memory/rollback/SPI/ABI artifact gate.

Read-only: never opens serial, USB, SDR, K6 power/PTT, or programmer.
Passing means ready for ATTENDED install review only, NOT flash permission.
Requires the exact GP0 compact+raw MCU ELF/bin pair, genuine complete fresh
2 MiB SPI backup with its verified manifest, and exact real ARM gate reports.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from k6_build_identity import image_build_id
from k6_ram0_audit import audit
from k6_user_store_migrate import BASE,END,locations,usage

EXPECTED_ROLLBACK_BUILD="d51e645b7196bbc0"
FLASH_LIMIT=122880
SPI_BYTES=2*1024*1024
EXPECTED_GP0_IMAGE_BUILD="e966028bfd0b617e"
MODULE_PGA_CODES=(0,9,11,12)


def digest(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_ok(flag,reason):
    if not flag:
        raise RuntimeError(reason)


def gate(image:Path,elf:Path,rollback:Path,
         spi:Path,spi_manifest:Path,
         pga_gate:Path,irq_gate:Path,raw_gate:Path,module_manifest:Path)->dict:
    paths=[image,elf,rollback,spi,spi_manifest,pga_gate,irq_gate,raw_gate,module_manifest]
    for p in paths:require_ok(p.is_file(),f"Missing prerequisite: {p}")
    image_bytes=image.read_bytes()
    rollback_bytes=rollback.read_bytes()
    require_ok(110000<=len(image_bytes)<=FLASH_LIMIT,"GP0 image too large or unexpectedly small")
    require_ok(image_build_id(image_bytes)==EXPECTED_GP0_IMAGE_BUILD,
               "GP0 candidate build identity mismatch")
    require_ok(image_build_id(rollback_bytes)==EXPECTED_ROLLBACK_BUILD,
               "Cannot recover exact radio baseline: rollback image differs")
    with tempfile.TemporaryDirectory(prefix="gp0-elf-match-") as d:
        extracted=Path(d)/"real.bin"
        subprocess.run(["llvm-objcopy","-O","binary",str(elf),str(extracted)],
                       check=True,capture_output=True,timeout=30)
        require_ok(extracted.read_bytes()==image_bytes,"ELF and image have different firmware bytes")
    mem=audit(str(elf),mode="gp0-pga")
    require_ok(mem["arena_bytes"]==12800 and mem["ram0_free"]>=256
               and mem["stack_reservation"]>=4096,"GP0 memory safety limit rejected")
    require_ok(spi.stat().st_size==SPI_BYTES,"Fresh SPI image is incomplete")
    recorded=json.loads(spi_manifest.read_text())
    spi_sha=digest(spi)
    require_ok(recorded.get("fresh_backup") is True and recorded.get("read_only") is True,
               "SPI manifest does not identify completed read-only fresh snapshot")
    require_ok(recorded.get("radio_build_id")==EXPECTED_ROLLBACK_BUILD,
               "SPI provenance does not match rollback radio identity")
    require_ok(recorded.get("all_spot_reads_exact") is True
               and len(recorded.get("repeat_read_spot_addresses",[]))==4,
               "SPI snapshot lacks four independently repeated sector comparisons")
    require_ok(recorded.get("spi_sha256")==spi_sha and recorded.get("spi_bytes")==SPI_BYTES,
               "SPI checksum or byte count disagrees with verified manifest")
    blob=spi.read_bytes()
    cat=locations(blob[BASE:END])
    usage_metrics=usage(cat)
    require_ok(len(cat)>=1 and all(isinstance(slot,int) for slot in cat),
               "KUL2 catalog entry types invalid")
    require_ok(all(0<=slot<=31 and 0<length<=16384
                   for slot,(_start,length) in cat.items()),
               "KUL2 catalog has invalid slot ID or object lengths")
    module_objects=[]
    for slot,(addr,n) in sorted(cat.items()):
        module=blob[BASE+addr:BASE+addr+n]
        if module.startswith(b"K6M"):
            require_ok(n>=24 and module[12]<=30,
                       f"Existing module slot {slot} requires API above 30")
            require_ok(n<=mem["arena_bytes"],
                       f"Existing module slot {slot} exceeds compact 12800B arena")
            module_objects.append({"slot":slot,"bytes":n,"api":module[12]})
    image_sha=hashlib.sha256(image_bytes).hexdigest()
    pga=json.loads(pga_gate.read_text())
    irq=json.loads(irq_gate.read_text())
    raw=json.loads(raw_gate.read_text())
    require_ok(pga.get("result")=="PASS" and pga.get("expected_feature_present") is True
               and pga.get("exact_pga_restore") is True
               and pga.get("invalid_code_rejected_without_mutation") is True
               and pga.get("simulated_SPI_unchanged") is True
               and pga.get("compiled_module_return")==29,
               "Actual ARM PGA gate failed or lacks cleanup checks")
    require_ok(irq.get("result")=="PASS"
               and irq.get("vector_restored") is True
               and irq.get("pcm_and_dma_pointers_cleared") is True,
               "Actual ARM GP0 DMA/vector gate failed")
    require_ok(raw.get("raw_buffer_exact") is True and raw.get("lost")==0
               and raw.get("samples")==4096 and raw.get("irq_halves")==512,
               "Actual ARM GP0 RAW DMA gate failed")
    for n,r in ((0,pga),(1,irq),(2,raw)):
        require_ok(r.get("firmware_sha256")==image_sha and r.get("firmware_bytes")==len(image_bytes),
                   f"ARM gate {n} was run on an unrelated firmware image")
    mod=json.loads(module_manifest.read_text())
    require_ok(mod.get("staged_only") is True and mod.get("firmware_build_id_needed")==EXPECTED_GP0_IMAGE_BUILD,
               "Wrong staged module manifest target")
    rows=mod.get("modules",[])
    require_ok(sorted(int(x["pga_code"]) for x in rows)==list(MODULE_PGA_CODES),
               "Missing GP0 baseline or PGA 9/11/12")
    for r in rows:
        p=module_manifest.parent / f"gp0-pga-{r['pga_code']}-vfo446.bin"
        require_ok(p.exists() and digest(p)==r["sha256"]
                   and p.stat().st_size==r["bytes"]
                   and r["target_vfo_hz"]==446000000
                   and r["estimated_scratch_headroom_bytes"]>=4806
                   and not r.get("installed",True),
                   f"Staged GP0 module variant {r['pga_code']} missing/mismatched")
    return {
        "result":"PASS",
        "mode":"offline-artifact-preflash-review",
        "radio_hardware_touched":False,
        "automated_flash_authorized":False,
        "attended_flash_review_possible":True,
        "radio_previously_confirmed_build":EXPECTED_ROLLBACK_BUILD,
        "rollback_firmware_sha256":digest(rollback),
        "fresh_spi_sha256":spi_sha,
        "fresh_spi_verified_bytes":SPI_BYTES,
        "fresh_spi_four_independent_sector_matches":True,
        "KUL2_catalog":usage_metrics,
        "KUL2_modules_checked":module_objects,
        "experimental_firmware_build_id":EXPECTED_GP0_IMAGE_BUILD,
        "experimental_firmware_sha256":image_sha,
        "experimental_firmware_bytes":len(image_bytes),
        "flash_headroom_bytes":FLASH_LIMIT-len(image_bytes),
        "memory":mem,
        "physical_analog_pga_gain_tested":False,
        "raw_FSK_receiver_physical_tested":False,
        "retune_required":False,
        "gp0_module_frequency_hz":446000000,
        "physical_attended_bootloader_recovery_required":True,
    }


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for opt in ("image","elf","rollback","spi","spi_manifest","pga_gate","irq_gate","raw_gate","module_manifest"):
        ap.add_argument("--"+opt.replace("_","-"),type=Path,required=True)
    ap.add_argument("--json-out",type=Path)
    a=ap.parse_args()
    params={key:getattr(a,key) for key in
            ("image","elf","rollback","spi","spi_manifest","pga_gate","irq_gate","raw_gate","module_manifest")}
    result=gate(**params)
    print(json.dumps(result,sort_keys=True,indent=2))
    if a.json_out:
        with a.json_out.open("x") as f:json.dump(result,f,indent=2,sort_keys=True)


if __name__=="__main__":
    main()
