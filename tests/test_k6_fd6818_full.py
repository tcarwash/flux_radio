"""Full Flux host validation on original FD6818; no bench/serial writes."""
from __future__ import annotations
import contextlib
import hashlib
import json
import io
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import flux_k6_fd6818_full as full

PRIVATE_SPI = (Path.home() /
    'radio-backups/k6-orange-v022/firmware-full-20261208-1852/spi-1.bin')


def test_full_build_report_has_staged_abi_and_safety():
    if not full.IMAGE.exists():
        pytest.skip('full Flux stage not built')
    stored=json.loads((full.OUT/'full-build-receipt.json').read_text())
    from k6_target_packs import describe
    selected=stored['packs']
    plan=describe('k6-fd6818',selected,enforce=True)
    receipt=full.inspect(plan=plan)
    assert stored==receipt
    assert receipt['target']=='k6-fd6818'
    assert receipt['profile']=='-'.join(selected)
    assert receipt['image_bytes']>90_000
    assert receipt['flash_remaining_bytes']>=512
    assert receipt['static_ram_bytes']<20_000
    assert receipt['module_api_level']==23
    assert receipt['modules_installed']==[]
    assert receipt['module_install_allowed'] is True
    assert receipt['modules_pending_install']==plan['modules_pending_install']
    assert receipt['broadcast_fm_menu_enabled'] is False
    assert receipt['normal_vhf_uhf_fm_enabled'] is True
    assert receipt['tx_allowed'] is False
    assert receipt['external_nor_writes_allowed'] is True
    assert receipt['external_nor_write_range']==['0x110000','0x190000']
    assert receipt['calibration_writes_allowed'] is False
    assert receipt['stock_formatting_allowed'] is False
    assert receipt['hardware_flash_allowed'] is False


def test_generated_code_guards_every_flash_write_and_tx_entry():
    if not full.STAGE.exists():
        pytest.skip('full Flux generated source not present')
    nor=(full.STAGE/'src/drivers/norflash.rs').read_text()
    radio=(full.STAGE/'src/device/radio.rs').read_text()
    main=(full.STAGE/'src/main.rs').read_text()
    pager=(full.STAGE/'src/app/pager.rs').read_text()
    launcher=(full.STAGE/'src/app/launcher.rs').read_text()
    keyfn=(full.STAGE/'src/app/keyfn.rs').read_text()
    assert '#[cfg(not(k6_no_native_fm))]\n    LauncherEntry::FmRadio' in launcher
    assert '#[cfg(not(k6_no_native_fm))]\n        KeyFunction::FmRadio' in keyfn
    assert 'LauncherEntry::Blowfang' in launcher  # module catalog preserved
    assert 'LauncherEntry::ChannelMgr' in launcher

    for name in ('write_enable(', 'write_page(', 'write_bytes(', 'erase_sector(', 'erase_chip('):
        snippet=nor[nor.index(name):nor.index(name)+270]
        assert 'k6_fd6818_stock_preserve' in snippet
        assert 'return;' in snippet
    for name in ('enter_tx(', 'enter_tx_keyed(', 'transmit_afsk(', 'enter_tx_sstv('):
        start=radio.index('pub fn '+name)
        assert '#[cfg(k6_fd6818_stock_preserve)]' in radio[start:start+450]
    assert 'chip_id != 0x4819' in main
    assert '!cfg!(k6_fd6818_stock_preserve) && !storage.is_first_boot_done()' in main
    assert 'cfg!(k6_fd6818_stock_preserve) { 23 }' in pager


@pytest.mark.parametrize('env,needle', [
    ({'K6_FD6818_STOCK_PRESERVE':'0'},'preservation'),
    ({'K6_AURA_FEATURES':'blowfang-host,fd6818b'},'shared Base host features'),
    ({'K6_OTA_SERVICE':'1'},'Unverified OTA/voice'),
    ({'K6_NATIVE_FM':'1'},'broadcast FM tuner unverified'),
    ({'K6_FSK_RX_SERVICE':'1'},'explicitly RX-only'),
    ({'K6_USER_STORE':'1'},'read-only firmware requires')
])
def test_wrapper_rejects_unsafe_settings_before_any_build(env,needle):
    runenv=os.environ.copy()
    for key in ('K6_AURA_FEATURES','K6_FD6818_STOCK_PRESERVE',
                'K6_OTA_SERVICE','K6_SOTTO_SERVICE','K6_FSK_RX_SERVICE',
                'K6_NATIVE_FM', 'K6_USER_STORE', 'K6_FD6818_RX_ONLY_DATA'):
        runenv.pop(key,None)
    runenv.update(env)
    out=subprocess.run(['sh',str(full.BUILD)],cwd=ROOT,env=runenv,
                       capture_output=True,text=True,timeout=4)
    assert out.returncode != 0
    assert needle in out.stderr


@pytest.mark.parametrize('chip,should_start',[(0x4819,True),(0x4829,False)])
def test_full_flux_original_chip_emulation_and_factory_nor_preservation(chip,should_start):
    if not full.IMAGE.exists():
        pytest.skip('full Flux image not built')
    from sim.k6emu.__main__ import K6Board, SPI1
    path=PRIVATE_SPI if PRIVATE_SPI.is_file() else None
    b=K6Board(full.IMAGE,spi_image=path,collect_mmio=False)
    b.fd_regs[0]=chip
    original=hashlib.sha256(b.flash_data).hexdigest()
    commands=[]
    old=b._flash_transfer
    def trace(byte):
        if b.flash_command is None:
            commands.append(byte)
        return old(byte)
    b._flash_transfer=trace
    with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())):
        b.run(2_200_000)
    assert b.fault is None and not b.powered_off
    if should_start:
        stock=PRIVATE_SPI.read_bytes() if PRIVATE_SPI.is_file() else bytes([255])*len(b.flash_data)
        changed={p for p in range(0,len(stock),0x1000)
                 if b.flash_data[p:p+0x1000]!=stock[p:p+0x1000]}
        assert changed == {0x110000,0x111000}
        assert b.flash_data[0x110000:0x110004]==b'KUL2'
        assert b.flash_data[0x10f000:0x110000]==stock[0x10f000:0x110000]
        assert not any(p<0x110000 or p>=0x190000 for p in changed)
        assert 0x20 in commands and 0x02 in commands
    else:
        assert hashlib.sha256(b.flash_data).hexdigest()==original
        assert not ({0x06,0x02,0x20,0xc7} & set(commands))
    assert b.flash_wel is False
    assert 0xc7 not in commands
    assert not any(addr == 0x30 and value & 0x0e for addr,value in b.fd_writes)
    assert len(b.lcd_trace)>1000
    assert bool(b.gpio_odr['F'] & 0x80)
    if should_start:
        assert len(b.fd_writes)>10
        assert sum(x.bit_count() for row in b.screen.ram for x in row)>200
    else:
        assert len(b.fd_writes)==0


def test_original_source_evidence_survives_shared_stage_reuse(tmp_path,monkeypatch):
    """B-chip recompiles must not rewrite an original-chip safety record."""
    source=tmp_path/'historically-shared-stage'
    output=tmp_path/'original-output'
    image=output/'flux-fd6818.bin'
    output.mkdir()
    image.write_bytes(b'original FD6818 image, never B-chip code')
    monkeypatch.setattr(full,'BUILD_STAGE',source)
    monkeypatch.setattr(full,'OUT',output)
    monkeypatch.setattr(full,'STAGE',output/'source-evidence')
    monkeypatch.setattr(full,'IMAGE',image)
    for rel in full.EVIDENCE_FILES:
        p=source/rel;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text('ORIGINAL-PROTECTED: '+rel)
    full.save_source_evidence()
    full.verify_source_evidence()
    original=(full.STAGE/'src/app/pager.rs').read_text()
    # The exact source of this observed problem: the next build changes
    # the single shared generated checkout's ABI and RF policies.
    (source/'src/app/pager.rs').write_text('B-CHIP ABI, NO ORIGINAL GUARD')
    full.verify_source_evidence()
    assert (full.STAGE/'src/app/pager.rs').read_text()==original
    # Tampering with the image or snapshot after evidence capture fails.
    image.write_bytes(b'the other chip!')
    with pytest.raises(ValueError,match='does not match this image'):
        full.verify_source_evidence()
    image.write_bytes(b'original FD6818 image, never B-chip code')
    (full.STAGE/'src/app/pager.rs').write_text('tampered')
    with pytest.raises(ValueError,match='source evidence changed'):
        full.verify_source_evidence()
