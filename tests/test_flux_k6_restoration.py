"""K6-first source-restoration acceptance checks.

Build artifacts are synthetic *only* in these tampering tests. The
workstation's real pack is separately audited with the same verifier.
No fixture claims installed modules or physical radio verification.
"""
import hashlib
import json
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_k6_restoration as gate


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def fixtures(tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    pack=tmp_path/"reference"
    module_names=spec["reference_modules"]
    original=tmp_path/"original-fd6818.bin"
    receipt=tmp_path/"original-fd6818-receipt.json"
    catalog=tmp_path/"catalog"
    fw=save(pack/"firmware.bin",b"K6-B test firmware"*200)
    modules=[]
    for name in module_names:
        path=save(pack/f"modules/{name}/module.bin",(name*40).encode())
        manifest=save(path.parent/"manifest.json",json.dumps({
            "format":1,"build_id":"test","library":[
                {"kind":"module","file":"module.bin","level":21}],
            "sha256":{"module.bin":sha(path)}}).encode())
        modules.append(dict(name=name,id="test."+name,api_level=21,
                            path=f"modules/{name}/module.bin",sha256=sha(path),
                            manifest_sha256=sha(manifest)))
    pages=[]
    for name in ("channel-system.bin","iq-system.bin","settings-system.bin"):
        path=save(pack/name,name.encode())
        pages.append(dict(path=name,sha256=sha(path),bytes=path.stat().st_size))
    theme=save(pack/"theme.fluxtheme",b"theme")
    splash=save(pack/"boot-splash.bin",b"splash")
    used=fw.stat().st_size
    lock={
        "format":1,"target":"fd6818b","packs":spec["reference_packs"],
        "firmware":{"path":"firmware.bin","bytes":used,"sha256":sha(fw),
                    "capabilities_verified":False},
        "modules":modules,
        "flash_budget":{"pass":True,"used":used,"limit":122880,
                        "remaining":122880-used},
        "install":{"automatic":False},
        "storage":{"system_pages":pages},
        "theme_package":{"path":"theme.fluxtheme","sha256":sha(theme)},
        "boot_splash":{"path":"boot-splash.bin","sha256":sha(splash)},
    }
    (pack/"pack.lock.json").write_text(json.dumps(lock))
    (pack/"firmware.receipt.json").write_text(json.dumps({
        "target":"fd6818b","packs":spec["reference_packs"],
        "firmware_bytes":used,"firmware_sha256":sha(fw),
        "cargo_features":["fd6818b"],"radio_attested":False
    }))
    extra=["aprs-kiss-rx","rflimits","rffskrx","rffsktx","rfbaseb"]
    for name in [*spec["required_catalog_modules"],*extra]:
        folder=catalog/name
        if name in module_names:
            code=(pack/f"modules/{name}/module.bin").read_bytes()
        else:
            code=(name*30).encode()
        m=save(folder/"module.bin",code)
        save(folder/"manifest.json",json.dumps({
            "format":1,"build_id":"test",
            "library":[{"kind":"module","file":"module.bin","level":21}],
            "sha256":{"module.bin":sha(m)}}).encode())
    image=save(original,b"FD6818 test firmware"*100)
    import flux_k6_fd6818_full as original_builder
    evidence_dir=receipt.parent/"source-evidence"
    hashes={}
    for rel in original_builder.EVIDENCE_FILES:
        path=save(evidence_dir/rel,("FD6818 bounded safety evidence "+rel).encode())
        hashes[rel]=sha(path)
    save(evidence_dir/"evidence.json",json.dumps({
        "schema":1,"target":"k6-fd6818",
        "source_pin":original_builder.AURA_PIN,
        "image_sha256":sha(image),"files":hashes
    }).encode())
    receipt.write_text(json.dumps({
        "target":spec["original_target"],"packs":spec["original_packs"],
        "image_bytes":image.stat().st_size,"image_sha256":sha(image),
        "flash_remaining_bytes":12000,"module_api_level":23,
        "tx_allowed":False,"fsk_tx_allowed":False,
        "calibration_writes_allowed":False,"stock_formatting_allowed":False,
        "hardware_flash_allowed":False,
        "external_nor_write_range":spec["original_nor_write_range"]
    }))
    return pack,catalog,original,receipt


def test_source_gate_passes_both_targets_but_blocks_uv21(fixtures):
    report=gate.audit(*fixtures)
    assert report["artifact_integrity_verified"]
    assert report["source_baseline_preserved"] is False
    assert report["live_reference"]["candidate_firmware_capabilities_verified"] is False
    assert report["fd6818b_catalog"]["visible"]==12
    assert report["fd6818b_build"]["modules"]==["surf","explore_scan","cardlink"]
    assert report["original_fd6818_build"]["module_abi"]==23
    assert len(report["known_surf_regressions"])==4
    assert report["k6_physical_restoration_verified"] is False
    assert report["uv21_rollout_unlocked"] is False
    assert report["radios_contacted"] is False and report["flash_writes"] is False


def test_firmware_tampering_is_rejected(fixtures):
    pack,*_=fixtures
    with (pack/"firmware.bin").open("ab") as f:f.write(b"BAD")
    with pytest.raises(ValueError,match="checksum/size"):
        gate.audit(*fixtures)


def test_module_catalog_source_drift_is_rejected(fixtures):
    pack,catalog,*_=fixtures
    (catalog/"surf"/"module.bin").write_bytes(b"wrong-version")
    with pytest.raises(ValueError,match="differs from the four-pack"):
        gate.audit(*fixtures)


def test_missing_catalog_module_is_rejected(fixtures):
    _,catalog,*_=fixtures
    (catalog/"gw"/"manifest.json").unlink()
    with pytest.raises(ValueError,match="missing required gw"):
        gate.audit(*fixtures)


def test_bad_target_or_unattested_install_claim_rejected(fixtures):
    pack,*_=fixtures
    path=pack/"pack.lock.json"
    lock=json.loads(path.read_text());lock["target"]="uv21"
    path.write_text(json.dumps(lock))
    with pytest.raises(ValueError,match="wrong|must be FD6818B"):
        gate.audit(*fixtures)
    lock["target"]="fd6818b"
    lock["install"]["automatic"]=True
    path.write_text(json.dumps(lock))
    with pytest.raises(ValueError,match="physical install readiness"):
        gate.audit(*fixtures)


@pytest.mark.parametrize("field,value",[
    ("tx_allowed",True),("hardware_flash_allowed",True),
    ("calibration_writes_allowed",True),("stock_formatting_allowed",True),
    ("module_api_level",6),("external_nor_write_range",["0","0xfffffff"]),
])
def test_original_chip_stays_rx_only_and_kul2_confined(fixtures,field,value):
    *_,receipt=fixtures
    obj=json.loads(receipt.read_text());obj[field]=value
    receipt.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        gate.audit(*fixtures)


def test_manifest_cannot_escape_package_directory(fixtures):
    pack,*_=fixtures
    path=pack/"pack.lock.json"
    lock=json.loads(path.read_text())
    lock["firmware"]["path"]="../original-fd6818.bin"
    path.write_text(json.dumps(lock))
    with pytest.raises(ValueError,match="out-of-pack"):
        gate.audit(*fixtures)


def test_contract_uses_one_reference_pack_graph_and_documents_surf_issues():
    spec=json.loads(gate.SPEC.read_text())
    assert spec["reference_packs"]==["base","scan","designer","data"]
    assert spec["original_packs"]==["base","scan","designer"]
    assert len(spec["known_surf_failures"])==4
    for name in ("SURF","EXPLORE","VFO","Designer","Data","KUL2"):
        assert any(name in item for item in spec["physical_reference_acceptance"])


def test_original_source_snapshot_tampering_rejected_by_release_gate(fixtures):
    pack,catalog,image,receipt=fixtures
    src=receipt.parent/"source-evidence"/"src/app/pager.rs"
    src.write_text("B-chip source was swapped in")
    with pytest.raises(ValueError,match="altered original K6 source evidence"):
        gate.audit(pack,catalog,image,receipt)


def test_original_source_manifest_bound_to_image(fixtures):
    pack,catalog,image,receipt=fixtures
    evidence=receipt.parent/"source-evidence"/"evidence.json"
    entry=json.loads(evidence.read_text())
    entry["image_sha256"]="0"*64
    evidence.write_text(json.dumps(entry))
    with pytest.raises(ValueError,match="source evidence/image identity mismatch"):
        gate.audit(pack,catalog,image,receipt)


def test_surf_report_zero_failure_baseline_rejects_historical_regressions(tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    assert spec['max_allowed_surf_failures']==0
    log=tmp_path/'pytest.log'
    log.write_text(''.join('FAILED '+name+' - AssertionError\n' for name in spec['known_surf_failures'])
                  +'4 failed, 130 passed in 135.63s (0:02:15)\n')
    # Those four failures used to be recorded as known, but now that
    # they are fixed their recurrence must fail the release gate.
    with pytest.raises(ValueError,match='SURF regression budget exceeded'):
        gate.check_surf_report(log,spec)
    log.write_text('168 passed in 137.87s (0:02:17)\n')
    result=gate.check_surf_report(log,spec)
    assert result['passed']==168 and result['failed']==0
    assert not result['new_failures']
    assert result['all_surf_regressions_resolved']


def test_surf_report_disallows_silent_regressions(tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    log=tmp_path/'bad.log'
    log.write_text('FAILED tests/test_k6_surf.py::new_receiver_bug - AssertionError\n'
                   '1 failed, 133 passed in 30.00s\n')
    with pytest.raises(ValueError,match='new K6 regression'):
        gate.check_surf_report(log,spec)
    log.write_text('FAILED '+spec['known_surf_failures'][0]+' - AssertionError\n'
                   '1 failed, 12 passed in 3.00s\n')
    with pytest.raises(ValueError,match='incomplete'):
        gate.check_surf_report(log,spec)


def test_dynamic_live_cli_registration_counts_as_commands(tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    script=tmp_path/"k6_dynamic.py"
    commands=list(spec["live_reference"]["required_host_commands"])
    static=[name for name in commands if name not in ("install-module","remove-module")]
    script.write_text("import argparse\np=argparse.ArgumentParser()\n" +
                      "".join(f"p.add_parser({name!r})\n" for name in static) +
                      "for name in ('install-module','remove-module'):\n"
                      "    p.add_parser(name)\n")
    result=gate.check_live_reference(spec,host_cli=script)
    assert result["host_command_inventory_complete"]
    assert result["missing_host_commands"]==[]


def test_live_firmware_signatures_are_negative_guards_not_attestation(fixtures, tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    pack,catalog,original,receipt=fixtures
    candidate=pack/"firmware.bin"
    result=gate.check_live_reference(spec,candidate_image=candidate)
    assert result["candidate_missing_binary_signatures"]==[
        "capability_record", "lcd_snapshot_record", "live_v1_framing"]
    assert not result["core_flash_promotion_allowed"]
    assert not result["candidate_firmware_capabilities_verified"]

    # All three markers present would still NOT imply real hardware
    # functionality, module UI behavior or permission to flash.
    mock=tmp_path/"mock.bin"
    mock.write_bytes(b"FLXLV1FLCPFLSC")
    result=gate.check_live_reference(spec,candidate_image=mock)
    assert result["candidate_missing_binary_signatures"]==[]
    assert all(result["candidate_binary_signatures"].values())
    assert result["core_flash_promotion_allowed"] is False
    assert result["candidate_firmware_capabilities_verified"] is False


def test_live_reference_reveals_missing_commands_without_claiming_firmware_parity(tmp_path):
    spec=json.loads(gate.SPEC.read_text())
    path=tmp_path/'live.py'
    path.write_text('p.add_parser("status")\n')
    report=gate.check_live_reference(spec,path)
    assert report['status']=='host-command-gap'
    assert 'screenshot' in report['missing_host_commands']
    assert 'install-module' in report['missing_host_commands']
    assert 'module_ui' in report['required_firmware_features']
    path.write_text('\n'.join(f'p.add_parser({name!r})' for name in spec['live_reference']['required_host_commands']))
    report=gate.check_live_reference(spec,path)
    assert report['host_command_inventory_complete']
    assert report['status']=='candidate-evidence-pending'
    assert not report['candidate_firmware_capabilities_verified']
