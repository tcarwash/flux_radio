"""Opt-in cable regression against the compiled firmware in Unicorn."""
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_pack_install

import k6_install
from k6_build_identity import image_build_id
from k6_install import CABLE_HANDSHAKE, CMD_CAPS, CMD_END, CPS_HEADER, Cable, InstallError, k6mod

TEST_KEY = bytes(range(16))


class SimulatedSerial:
    """Advance the simulated CPU while the real cable client waits for bytes."""

    def __init__(self, board):
        self.board = board
        self.offset = 0
        self.closed = False
        self.requests = []

    def reset_input_buffer(self):
        self.offset = len(self.board.uart_tx)

    def write(self, data):
        self.requests.append(bytes(data))
        self.board.inject_uart_rx(data)
        return len(data)

    def read(self, size):
        if self.offset == len(self.board.uart_tx):
            self.advance(65536)
        data = bytes(self.board.uart_tx[self.offset:self.offset + size])
        self.offset += len(data)
        return data

    def close(self):
        self.closed = True

    def advance(self, instructions):
        self.board.run(instructions)
        assert not self.board.fault, self.board.fault

    def monotonic(self):
        return self.board.cycles / 96_000_000

    def sleep(self, seconds):
        self.advance(round(seconds * 96_000_000 / self.board.cpi))


@pytest.fixture
def simulated_radio(tmp_path, monkeypatch):
    def start(image, *, cable_only=False, system_bank=None, spi_snapshot=None):
        pytest.importorskip("unicorn")
        from sim.k6emu.__main__ import K6Board

        keyed = tmp_path / "keyed-firmware.bin"
        keyed.write_bytes(image if cable_only else k6mod.key_image(image, TEST_KEY))
        board = K6Board(keyed, collect_mmio=False)
        if spi_snapshot is not None:
            assert len(spi_snapshot)==0x200000
            board.flash_data[:]=spi_snapshot
        # An erased chip with Aura's first-boot marker is sufficient for boot.
        if spi_snapshot is None:board.flash_data[0xB000:0xB004] = b"AURA"
        if system_bank is not None:
            from k6_user_store_migrate import BASE, END, compact
            assert len(system_bank) == 0x64000
            board.flash_data[0x19c000:0x200000] = system_bank
            if spi_snapshot is None:board.flash_data[BASE:END] = compact({})[0]
        port = SimulatedSerial(board)
        port.advance(70_000_000)

        # Both sides use virtual time even when Unicorn runs slower than the radio.
        monkeypatch.setattr(k6_install, "time", SimpleNamespace(
            monotonic=port.monotonic, sleep=port.sleep, time=time.time,
        ))
        return port
    return start


def test_compiled_cable_dispatch(simulated_radio):
    """Distinct opcodes must reach CAPS, INFO, SERIAL, unknown-command and END handlers."""
    image_path = os.environ.get('K6_SIM_DISPATCH_IMAGE')
    if not image_path:
        pytest.skip('set K6_SIM_DISPATCH_IMAGE to a cable-only starter firmware.bin')
    port = simulated_radio(Path(image_path).read_bytes(), cable_only=True)
    before = bytes(port.board.flash_data)
    cable = Cable(port, log=lambda _: None)
    assert cable.handshake(CABLE_HANDSHAKE, wait=3.0)
    assert cable.capabilities()['cable_only']
    info = cable.info()
    assert info['protocol'] in (2, 4, 5) and info['slots'] == 32
    assert info['arena'] > 0
    assert cable.serial_watermark() == 0
    with pytest.raises(InstallError, match='refused command 0x7e'):
        cable.call(0x7e)
    assert bytes(port.board.flash_data) == before
    assert cable.call(CMD_END) == b''


def test_compiled_cable_only_install(simulated_radio, monkeypatch):
    """Exercise a starter's real module upload and readback without a signing key."""
    pack_path = os.environ.get('K6_SIM_STARTER_PACK')
    if not pack_path:
        pytest.skip('set K6_SIM_STARTER_PACK to a cable-only starter build directory')
    pack = Path(pack_path)
    port = simulated_radio((pack / 'firmware.bin').read_bytes(), cable_only=True)
    lock=json.loads((pack/'pack.lock.json').read_text())
    if lock.get('storage',{}).get('format')==2:
        from k6_user_store_migrate import compact,BASE,END
        port.board.flash_data[BASE:END]=compact({})[0]
    monkeypatch.setattr(k6_install, 'open_port', lambda _: port)
    spec = json.loads(k6_pack_install.DEFAULT.read_text())
    messages = []
    k6_pack_install.provision_pack(pack, spec, 'simulated', action='install', log=messages.append)
    assert '  bundled modules installed and read back successfully' in messages
    assert port.closed


def test_compiled_base_cable(simulated_radio):
    image_path = os.environ.get("K6_SIM_BASE_IMAGE")
    if not image_path:
        pytest.skip("set K6_SIM_BASE_IMAGE to a Base firmware.bin from tools/k6.py matrix --build")
    image = Path(image_path).read_bytes()
    port = simulated_radio(image)
    before = bytes(port.board.flash_data)
    cable = Cable(port, log=lambda _: None)
    assert cable.handshake(CABLE_HANDSHAKE, wait=3.0)

    reported = cable.capabilities()
    assert reported["format"] == 2
    assert reported["build_id"] == image_build_id(image)
    assert reported["module_loader"]
    assert not reported["scanner"]
    assert not reported["fsk_rx"]
    assert cable.authenticated_capabilities(TEST_KEY) == reported
    with pytest.raises(InstallError, match="expected module key"):
        cable.authenticated_capabilities(bytes(reversed(TEST_KEY)))

    assert sum(req.startswith(bytes([CPS_HEADER, CMD_CAPS])) for req in port.requests) == 3
    assert bytes(port.board.flash_data) == before


def test_compiled_scan_data_pack_preflight(simulated_radio, tmp_path, monkeypatch):
    pack_path = os.environ.get("K6_SIM_SCAN_DATA_PACK")
    if not pack_path:
        pytest.skip("set K6_SIM_SCAN_DATA_PACK to the output of tools/k6.py build scan data")
    pack = Path(pack_path)
    port = simulated_radio((pack / "firmware.bin").read_bytes())
    before = bytes(port.board.flash_data)
    key_file = tmp_path / "synthetic.key"
    key_file.write_text(TEST_KEY.hex())
    monkeypatch.setattr(k6_install, "open_port", lambda _: port)
    spec = json.loads(k6_pack_install.DEFAULT.read_text())

    report = k6_pack_install.radio_preflight(pack, spec, "simulated", key_file)

    assert set(report["packs"]) == {"base", "scan", "data"}
    assert report["build_id_match"]
    assert report["capabilities_match"]
    assert report["capability_report_authenticated"]
    assert report["key_possession_verified"]
    assert port.closed
    assert bytes(port.board.flash_data) == before


def test_compiled_pack_install_and_retry(simulated_radio, tmp_path, monkeypatch):
    pack_path = os.environ.get("K6_SIM_SCAN_DATA_PACK")
    if not pack_path:
        pytest.skip("set K6_SIM_SCAN_DATA_PACK to a built Scan + Data pack")
    pack = Path(pack_path)
    port = simulated_radio((pack / "firmware.bin").read_bytes())
    key_file = tmp_path / "synthetic.key"
    key_file.write_text(TEST_KEY.hex())
    monkeypatch.setattr(k6_install, "open_port", lambda _: port)
    spec = json.loads(k6_pack_install.DEFAULT.read_text())
    # Firmware reset is outside the emulator's cable tests. Keep this cable
    # session open for the second plan, using the same real UART transport.
    monkeypatch.setattr(Cable, "end", lambda _: None)
    opened = []
    real_open = k6_install.open_cable
    def open_once(*args, **kwargs):
        if not opened:
            opened.append(real_open(*args, **kwargs))
        return opened[0]
    monkeypatch.setattr(k6_install, "open_cable", open_once)
    messages = []

    # Interrupt the second upload before any part of it is committed. The
    # next plan must recognize the first verified module and finish the pack.
    send_image = Cable.send_image
    uploads = 0

    def interrupted(cable, image, transfer):
        nonlocal uploads
        uploads += 1
        if uploads == 2:
            raise OSError("simulated cable disconnect")
        return send_image(cable, image, transfer)

    with monkeypatch.context() as interruption:
        interruption.setattr(Cable, "send_image", interrupted)
        with pytest.raises(OSError, match="simulated cable disconnect"):
            k6_pack_install.provision_pack(pack, spec, "simulated", key_file,
                                           action="install", log=messages.append)
    assert uploads == 2
    messages.clear()
    k6_pack_install.provision_pack(pack, spec, "simulated", key_file,
                                   action="install", log=messages.append)
    after = bytes(port.board.flash_data)
    assert sum("already verified" in line for line in messages) == 1
    assert sum("module" in line and " B" in line for line in messages) == 3
    messages.clear()
    k6_pack_install.provision_pack(pack, spec, "simulated", key_file,
                                   action="install", log=messages.append)
    assert sum("already verified" in line for line in messages) == 4
    assert bytes(port.board.flash_data) == after


def test_compiled_designer_install(simulated_radio):
    image_path=os.environ.get("K6_SIM_DESIGNER_IMAGE")
    if not image_path:pytest.skip("set K6_SIM_DESIGNER_IMAGE")
    from k6_theme_package import pack
    port=simulated_radio(Path(image_path).read_bytes())
    cable=Cable(port,log=lambda _:None)
    assert cable.handshake(CABLE_HANDSHAKE,wait=3.0)
    assert cable.info()["protocol"]==3
    blob=pack("flux")
    base=0x110000+31*0x4000
    before=bytes(port.board.flash_data)
    r,_,_,_=cable.send_image(k6mod.image(blob,0,1,bytes(reversed(TEST_KEY)),lib=31,theme=True),1)
    assert r==-4
    assert bytes(port.board.flash_data)==before
    r,_,_,put=cable.send_image(k6mod.image(blob,0,2,TEST_KEY,lib=31,theme=True),2)
    assert (r,put)==(3,len(blob))
    assert cable.read(base,len(blob))==blob
    after=bytes(port.board.flash_data)
    assert after[:base]==before[:base] and after[base+len(blob):]==before[base+len(blob):]
    r,_,_,put=cable.send_image(k6mod.image(blob,0,3,TEST_KEY,lib=31,theme=True),3)
    assert (r,put)==(3,-7)
    assert bytes(port.board.flash_data)==after
    r,_,_,put=cable.send_image(k6mod.image(b"test",0,4,TEST_KEY,lib=31),4)
    assert (r,put)==(3,-7)
    assert bytes(port.board.flash_data)==after


def test_compiled_threepack_live_capabilities(simulated_radio, monkeypatch):
    """Run the exact staged three-pack image, not its host capability receipt."""
    pack_path = os.environ.get("K6_SIM_THREEPACK")
    if not pack_path:
        pytest.skip("set K6_SIM_THREEPACK to the staged named three-pack")
    import k6_live

    pack = Path(pack_path)
    spec = json.loads(k6_pack_install.DEFAULT.read_text())
    lock = k6_pack_install.verify_pack(pack, spec, require_attested=False)
    image = (pack / "firmware.bin").read_bytes()
    port = simulated_radio(image, cable_only=True)
    monkeypatch.setattr(k6_live, "time", SimpleNamespace(
        monotonic=port.monotonic, sleep=port.sleep, time=time.time,
    ))
    before = bytes(port.board.flash_data)
    live = k6_live.LiveLink(port, timeout=3.0, initial_seq=1)
    features = live.capabilities()["features"]
    assert {"module_caps", "screenshot", "virtual_keys"} <= set(features)
    caps = live.module_capabilities()
    print("compiled live capabilities:", json.dumps(caps, sort_keys=True))
    report = k6_pack_install.compatibility_report(lock, caps, image_build_id(image))
    assert report["build_id_match"] and report["capabilities_match"]
    assert caps["scanner"] and caps["designer"] and caps["cable_only"]
    assert not caps["fsk_rx"] and not caps["ota"] and not caps["sotto"]
    assert caps["module_api_max"] >= max(m["api_level"] for m in lock["modules"])
    assert not live.status()["transmitting"]
    assert len(live.screenshot()) == 1024
    assert bytes(port.board.flash_data) == before
    assert not report["install_ready"]


def test_compiled_research_threepack_live(simulated_radio, monkeypatch, tmp_path):
    """Exercise the research ELF and matching bank only in simulated hardware."""
    import hashlib
    import subprocess
    import k6_live
    from k6_pages import build_id
    elf_path = os.environ.get("K6_SIM_RESEARCH_ELF")
    bank_path = os.environ.get("K6_SIM_RESEARCH_BANK")
    if not elf_path or not bank_path:
        pytest.skip("set K6_SIM_RESEARCH_ELF and K6_SIM_RESEARCH_BANK")
    directory = Path(bank_path)
    receipt = json.loads((directory / "receipt.json").read_text())
    bank = (directory / "research-bank.bin").read_bytes()
    assert receipt["research_only"] is True and receipt["catalog_admitted"] is False
    assert hashlib.sha256(bank).hexdigest() == receipt["bank_sha256"]
    assert build_id(elf_path).hex() == receipt["build_id"]
    assert bank[:12] == b"KSD1" + bytes.fromhex(receipt["build_id"])
    binary = tmp_path / "emulator-only.bin"
    subprocess.run(["llvm-objcopy", "-O", "binary", elf_path, str(binary)], check=True)
    image = binary.read_bytes()
    assert len(image) <= 122368
    assert image_build_id(image) == receipt["build_id"]
    port = simulated_radio(image, cable_only=True, system_bank=bank)
    monkeypatch.setattr(k6_live, "time", SimpleNamespace(
        monotonic=port.monotonic, sleep=port.sleep, time=time.time,
    ))
    before = bytes(port.board.flash_data)
    live = k6_live.LiveLink(port, timeout=3.0, initial_seq=1)
    assert {"module_caps", "screenshot", "virtual_keys"} <= set(live.capabilities()["features"])
    caps = live.module_capabilities()
    print("research live-v2 capabilities:", json.dumps(caps, sort_keys=True))
    assert caps["build_id"] == receipt["build_id"]
    assert caps["scanner"] and caps["designer"] and caps["cable_only"]
    assert not caps["fsk_rx"] and not caps["ota"] and not caps["sotto"]
    assert not live.status()["transmitting"]
    assert len(live.screenshot()) == 1024
    assert bytes(port.board.flash_data) == before
    # Exercise the official read-only preflight against this compiled image.
    # Research artifacts do not have a release lockfile: substitute only the
    # verified artifact plan, not the live serial client or its reply.
    from contextlib import nullcontext
    plan = {"packs": ["base", "scan", "designer"],
            "capabilities": ["module-loader", "explore-scanner-api", "theme-renderer"],
            "modules": [], "firmware": {"path": binary.name}}
    monkeypatch.setattr(k6_pack_install, "verify_pack", lambda *a, **kw: plan)
    monkeypatch.setattr(k6_pack_install, "pack_port", lambda *_: nullcontext())
    monkeypatch.setattr(k6_install, "open_port", lambda *_: port)
    monkeypatch.setattr(k6_install, "open_cable", lambda *a, **kw: pytest.fail("legacy session used"))
    report = k6_pack_install.radio_preflight(tmp_path, {}, "simulated", transport="live")
    assert report["transport"] == "live"
    assert report["build_id_match"] and report["capabilities_match"]
    assert not report["install_ready"] and not report["build_identity_verified"]
    assert port.closed and bytes(port.board.flash_data) == before


def test_compiled_research_system_provision(simulated_radio, monkeypatch, tmp_path):
    """Exercise actual UART, Rust dispatcher, C installer and simulated NOR.
    Research only: no real serial opener or hardware client is available.
    """
    import hashlib
    import struct
    import subprocess
    import k6_live
    elf = os.environ.get("K6_SIM_PROVISION_ELF")
    directory = os.environ.get("K6_SIM_PROVISION_BANK")
    if not elf or not directory:
        pytest.skip("set K6_SIM_PROVISION_ELF and K6_SIM_PROVISION_BANK")
    directory = Path(directory)
    receipt = json.loads((directory / "receipt.json").read_text())
    bank = (directory / "research-bank.bin").read_bytes()
    build = bytes.fromhex(receipt["build_id"])
    assert receipt["research_only"] and not receipt["catalog_admitted"]
    assert hashlib.sha256(bank).hexdigest() == receipt["bank_sha256"]
    binary = tmp_path / "emulator-only.bin"
    subprocess.run(["llvm-objcopy", "-O", "binary", elf, str(binary)], check=True)
    image = binary.read_bytes()
    assert len(image) <= 122368 and image_build_id(image) == build.hex()
    # Start with no system pages. Keep an out-of-bank sentinel and verify it
    # alongside all other SPI bytes at the end.
    port = simulated_radio(image, cable_only=True, system_bank=b"\xff"*0x64000)
    monkeypatch.setattr(k6_live, "time", SimpleNamespace(
        monotonic=port.monotonic, sleep=port.sleep, time=time.time,
    ))
    live = k6_live.LiveLink(port, timeout=3.0, initial_seq=1)
    before = bytes(port.board.flash_data)
    def command(cmd, arg=0, payload=b""):
        assert isinstance(port, SimulatedSerial)
        return live.request_v2(cmd,arg,payload)
    def result(cmd, arg=0, payload=b""):
        return struct.unpack("<i",command(cmd,arg,payload))[0]
    assert live.module_capabilities()["build_id"] == build.hex()
    with pytest.raises(InstallError):
        command(0x88,0,b"wrong-id")
    assert bytes(port.board.flash_data) == before
    assert result(0x88,0,build) == 0
    assert result(0x8b) < 0 # no partial directory activation
    assert port.board.flash_data[0x19c000:0x19c004] == b"\xff"*4
    assert live.status()["transmitting"] is False
    # A disconnect must end the exclusive lease without accepting a stale
    # page commit or an unrelated v2 command while the bank is incomplete.
    assert result(0x88,0,build) == 0
    assert command(0x89,0,b"partial") == b""
    port.sleep(0.8)
    assert not live.status()["transmitting"]
    assert port.board.flash_data[0x19c000:0x19c004] == b"\xff"*4
    with pytest.raises(InstallError):
        command(0x8a,7)
    assert result(0x88,0,build) == 0
    with pytest.raises(InstallError):
        command(0x89,1,b"bad offset")
    assert port.board.flash_data[0x19c000:0x19c004] == b"\xff"*4
    assert result(0x88,0,build) == 0
    for i in (18,20,21,22,23):
        page = (directory / f"page{i}.k6s").read_bytes()
        for at in range(0,len(page),128):
            assert command(0x89,at,page[at:at+128]) == b""
        assert result(0x8a,len(page)) == len(page)
        assert port.board.flash_data[0x19c000:0x19c004] == b"\xff"*4
    assert result(0x8b) == 0
    assert bytes(port.board.flash_data[0x19c000:0x200000]) == bank
    assert bytes(port.board.flash_data[:0x19c000]) == before[:0x19c000]
    assert not live.status()["transmitting"]
    assert len(live.screenshot()) == 1024


def test_compiled_research_catalog_live_module(simulated_radio, monkeypatch, tmp_path):
    """Real compiled live installer with the actual smaller catalog module."""
    import subprocess
    import k6_live
    from k6_live_catalog_plan import catalog_inputs,plan
    from k6_user_store_migrate import BASE,END,compact,objects
    from k6_install import sign
    elf=os.environ.get("K6_SIM_PROVISION_ELF")
    directory=os.environ.get("K6_SIM_PROVISION_BANK")
    catalog=os.environ.get("K6_RESIDENT_CATALOG") or os.environ.get("K6_RESEARCH_CATALOG")
    if not all((elf,directory,catalog)):
        pytest.skip("set research ELF, bank and catalog paths")
    directory=Path(directory)
    catalog=Path(catalog)
    receipt=json.loads((directory/"receipt.json").read_text())
    assert receipt["research_only"] and not receipt["catalog_admitted"]
    bank=(directory/"research-bank.bin").read_bytes()
    binary=tmp_path/"emulator-only.bin"
    subprocess.run(["llvm-objcopy","-O","binary",elf,str(binary)],check=True)
    image=binary.read_bytes()
    assert image_build_id(image)==receipt["build_id"]
    resident=(catalog/"research-catalog.json").is_file()
    lock=json.loads((catalog/("research-catalog.json" if resident else "pack.lock.json")).read_text())
    entries,theme=catalog_inputs(catalog,lock,expected_build=receipt["build_id"])
    if resident:
        import hashlib
        assert lock["firmware_elf_sha256"]==hashlib.sha256(Path(elf).read_bytes()).hexdigest()
        assert lock["bank_sha256"]==receipt["bank_sha256"]
    port=simulated_radio(image,cable_only=True,system_bank=bank)
    # Seed an unrelated opaque object in the simulator only.
    existing={9:b"preserve me",200:b"opaque object"}
    raw=compact(existing)[0]
    port.board.flash_data[BASE:END]=raw
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(
        monotonic=port.monotonic,sleep=port.sleep,time=time.time))
    live=k6_live.LiveLink(port,timeout=3.0,initial_seq=1)
    assert live.module_capabilities()["build_id"]==receipt["build_id"]
    limit=live.library_limit()
    api=live.module_capabilities()["module_api_max"]
    _,report=plan(raw,entries,theme,live_limit=limit,api_max=api if resident else 24)
    row=next(r for r in report["catalog"] if r["id"].endswith(".explore_scan"))
    assert row["live_eligible"]
    module=next(e for e in entries if e["id"]==row["id"])
    envelope=sign(dict(module,slot=row["slot"],_auto=True),live.serial_watermark()+1,None)
    before=bytes(port.board.flash_data)
    result=live.mutate_library(envelope,baseline=True)
    assert result["verified"]
    expected={**existing,row["slot"]:envelope}
    if resident and os.environ.get("K6_SIM_EXPLORE_RUN")=="1":
        t=port.board.cycles
        port.board.key_events.extend([(t+96_000*1200,"EXIT",True),(t+96_000*1600,"EXIT",False)])
        launch=live.run_module(row["slot"],allow_higher_api=True,timeout=8)
        print("current EXPLORE completion",launch)
        assert launch["returned"] and launch["result"]>=0
        assert any("EXPLORE scan/list started" in r for r in launch["reports"])
        assert live.status()["standby_idle"]
        port.sleep(.5)
    if resident:
        surf=next(e for e in entries if e["id"].endswith(".surf"))
        row=next(r for r in report["catalog"] if r["id"]==surf["id"])
        assert row["live_eligible"] and row["api_level"]==34
        image=sign(dict(surf,slot=row["slot"],_auto=True),live.serial_watermark()+1,None)
        assert live.mutate_library(image,baseline=True)["verified"]
        expected[row["slot"]]=image
        assert objects(port.board.flash_data[BASE:END])==expected
        # Schedule physical keypad events in modeled time, not real RF.
        t=port.board.cycles
        port.board.key_events.extend([(t+96_000*1200,"EXIT",True),(t+96_000*1600,"EXIT",False)])
        launch=live.run_module(row["slot"],allow_higher_api=True,timeout=5)
        print("resident SURF completion",launch)
        assert launch["returned"] and launch["result"]>=0
        assert port.board.key_events_applied>=2
        # Check the exact production launcher scratch with its stable ID marker.
        import re
        trace=bytes(port.board.uart_tx).decode("ascii",errors="ignore")
        assert int(re.findall(r"scratch=(\d+) B",trace)[-1])>=6876
        assert int(re.findall(r"stack_free=(\d+) B",trace)[-1])>=1024
        if os.environ.get("K6_SIM_SURF_ZOOM")=="1":
            import itertools
            live.tune(146_520_000)
            from sim.k6emu.rx_dma import MEASURED_FREE_RUNNING_HZ
            # Snapshot consumes 64 DMA bytes per CIC input, not one bit per input.
            port.board.attach_rx_bits(itertools.cycle([0,0,1,1]),sample_rate=MEASURED_FREE_RUNNING_HZ)
            if os.environ.get("K6_SIM_IQ_TRACE")=="1":
                import ctypes
                from unicorn import UC_HOOK_CODE
                from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
                from collections import Counter
                assert receipt["build_id"]=="56e4335b0d1e2875"
                calls=Counter()
                def observe(uc,addr,size,data):
                    r0=ctypes.c_int32(uc.reg_read(UC_ARM_REG_R0)).value
                    if addr==0x0800f8d4:
                        calls[("entry",hex(r0),uc.reg_read(UC_ARM_REG_R1),uc.reg_read(UC_ARM_REG_R2))]+=1
                    elif addr==0x0801a3ac:
                        calls[("capture",hex(r0),hex(port.board.regs.get(0x40021018,0)),hex(port.board.regs.get(0x48000400,0)),port.board.rx_dma.transfers)]+=1
                    else:
                        calls[(hex(addr),r0)]+=1
                for address in (0x0800f8d4,0x0800f918,0x0801a3ac,0x0800f9b6,0x0800fab0):
                    port.board.uc.hook_add(UC_HOOK_CODE,observe,begin=address,end=address)
            t=port.board.cycles
            for ms,key in [(600,"1"),(1200,"1"),(1800,"1"),(5500,"3"),(6800,"EXIT")]:
                port.board.key_events.extend([(t+96000*ms,key,True),(t+96000*(ms+180),key,False)])
            zoom=live.run_module(row["slot"],allow_higher_api=True,timeout=10)
            print("SURF zoom completion",zoom)
            if os.environ.get("K6_SIM_IQ_TRACE")=="1":print("IQ TRACE",calls,"DMA",port.board.rx_dma.transfers)
            assert zoom["returned"] and zoom["result"]>=0
            iq=next((r for r in zoom["reports"] if r.startswith("iq f=")),None)
            assert iq is not None,zoom
            assert int(re.search(r"f=(\d+)",iq).group(1))>0,iq
    assert objects(port.board.flash_data[BASE:END])==expected
    assert bytes(port.board.flash_data[:BASE])==before[:BASE]
    assert bytes(port.board.flash_data[END:])==before[END:]
    assert not live.status()["transmitting"]


def test_compiled_research_live_theme(simulated_radio,monkeypatch,tmp_path):
    """Exact compiled five-page firmware; typed, append-only data install."""
    import subprocess
    import struct
    import k6_live
    from hashlib import sha256
    from k6_theme_package import pack
    from k6_user_store_migrate import BASE,END,compact,objects
    elf=os.environ.get("K6_SIM_THEME_ELF")
    directory=os.environ.get("K6_SIM_THEME_BANK")
    if not elf or not directory:pytest.skip("set K6_SIM_THEME_ELF and K6_SIM_THEME_BANK")
    directory=Path(directory)
    receipt=json.loads((directory/"receipt.json").read_text())
    bank=(directory/"research-bank.bin").read_bytes()
    assert receipt["research_only"] and not receipt["catalog_admitted"]
    assert sha256(bank).hexdigest()==receipt["bank_sha256"]
    build=bytes.fromhex(receipt["build_id"])
    binary=tmp_path/"emulator-only.bin"
    subprocess.run(["llvm-objcopy","-O","binary",elf,str(binary)],check=True)
    image=binary.read_bytes()
    assert image_build_id(image)==build.hex() and len(image)<=122368
    port=simulated_radio(image,cable_only=True,system_bank=bank)
    existing={0:b"occupied",9:b"reserved",200:b"opaque"}
    port.board.flash_data[BASE:END]=compact(existing)[0]
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(
        monotonic=port.monotonic,sleep=port.sleep,time=time.time))
    live=k6_live.LiveLink(port,timeout=3.0,initial_seq=1)
    assert live.module_capabilities()["build_id"]==build.hex()
    def request(cmd,arg=0,data=b""):
        assert isinstance(port,SimulatedSerial)
        return live.request_v2(cmd,arg,data)
    def result(cmd,arg=0,data=b""):
        return struct.unpack("<i",request(cmd,arg,data))[0]
    before=bytes(port.board.flash_data)
    with pytest.raises(InstallError):
        request(0x8c,16,b"wrong-id")
    with pytest.raises(InstallError):
        request(0x8c,9,build)
    def put(slot,data):
        assert result(0x8c,slot,build)==0
        for at in range(0,len(data),128):
            assert request(0x89,at,data[at:at+128])==b""
        return result(0x8a,len(data))
    theme=pack("flux",v9_only=receipt.get("theme_v9_only",False))
    if receipt.get("theme_v9_only"):assert put(16,pack("flux"))<0
    assert result(0x8c,16,build)==0
    assert request(0x89,0,theme[:128])==b""
    assert request(0x74)==b""
    assert bytes(port.board.flash_data)==before
    assert put(16,theme+b"\x00")<0
    damaged=bytearray(theme);damaged[-1]^=1
    assert put(16,damaged)<0
    assert put(0,theme)<0
    assert bytes(port.board.flash_data)==before
    assert put(16,theme)==len(theme)
    assert objects(port.board.flash_data[BASE:END])=={**existing,16:theme}
    assert bytes(port.board.flash_data[:BASE])==before[:BASE]
    assert bytes(port.board.flash_data[END:])==before[END:]
    after=bytes(port.board.flash_data)
    assert put(16,theme)<0
    assert bytes(port.board.flash_data)==after
    assert not live.status()["transmitting"]
    assert len(live.screenshot())==1024


def test_compiled_research_retains_original_radio_backup(simulated_radio,monkeypatch,tmp_path):
    """Boot the exact research ELF against the real, verified private SPI snapshot.
    No hardware access. Replace only exact old objects, keeping their archived bytes.
    """
    import subprocess
    import k6_live
    from k6_retained_upgrade import review,digest
    from k6_live_catalog_plan import catalog_inputs
    from k6_user_store_migrate import BASE,END,objects,locations
    from k6_install import sign
    elf=os.environ.get('K6_SIM_THEME_ELF')
    directory=os.environ.get('K6_SIM_THEME_BANK')
    catalog=os.environ.get('K6_RESIDENT_CATALOG')
    backup=os.environ.get('K6_RETAINED_SPI')
    if not all((elf,directory,catalog,backup)):pytest.skip('set exact ELF, bank, catalog and private backup')
    full=Path(backup).read_bytes()
    fresh=os.environ.get('K6_RETAINED_FRESH')=='1'
    if fresh:
        saved=json.loads(Path(backup).with_name('retention.json').read_text())
        assert saved['radio_id']=='e6af84bd' and saved['source_build']=='773cac6cbea9e419'
        assert saved['full_spi_sha256']==digest(full) and saved['radio_writes'] is False
        assert saved['kul2_second_pass_identical'] and saved['calibration_second_pass_identical']
        assert saved['bank_sha256']==digest(full[BASE:END])
        assert saved['calibration_sha256']==digest(full[0xf000:0x10000])
    else:
        assert digest(full)=='d6699a6e867e83a6b3699fc6f757b8e2177f73cd853de22723cf15e28ba5f957'
    assert len(full)==0x200000
    raw=full[BASE:END];old=objects(raw)
    assert len(old)==(29 if fresh else 28)
    directory=Path(directory);receipt=json.loads((directory/'receipt.json').read_text())
    bank=(directory/'research-bank.bin').read_bytes()
    assert receipt['research_only'] and not receipt['catalog_admitted'] and digest(bank)==receipt['bank_sha256']
    catalog=Path(catalog);lock=json.loads((catalog/'research-catalog.json').read_text())
    assert lock['firmware_elf_sha256']==digest(Path(elf).read_bytes()) and lock['bank_sha256']==receipt['bank_sha256']
    entries,theme=catalog_inputs(catalog,lock,expected_build=receipt['build_id'])
    approvals={e['id']:dict(slot=s,sha256=digest(old[s])) for e,s in zip(entries,(0,8))}
    report=review(raw,entries,theme,replacements=approvals)
    binary=tmp_path/'emulator-only.bin'
    subprocess.run(['llvm-objcopy','-O','binary',elf,str(binary)],check=True)
    image=binary.read_bytes()
    assert image_build_id(image)==receipt['build_id']
    port=simulated_radio(image,cable_only=True,system_bank=None if fresh else bank,spi_snapshot=full)
    assert bytes(port.board.flash_data[BASE:END])==raw
    assert bytes(port.board.flash_data[0xf000:0x10000])==full[0xf000:0x10000]
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep,time=time.time))
    live=k6_live.LiveLink(port,timeout=3.0,initial_seq=1)
    assert live.module_capabilities()['build_id']==receipt['build_id']
    assert live.library_directory()==locations(raw)
    if fresh:
        import struct
        before=bytes(port.board.flash_data)
        assert before[0x19c000:0x200000]==full[0x19c000:0x200000]
        def cmd(c,a=0,b=b''):
            assert isinstance(port,SimulatedSerial)
            return live.request_v2(c,a,b)
        def result(c,a=0,b=b''):
            return struct.unpack('<i',cmd(c,a,b))[0]
        build=bytes.fromhex(receipt['build_id'])
        # Real old system directory, not an erased bank or preinstalled new pages.
        assert result(0x88,0,build)==0
        for i in (18,20,21,22,23):
            page=(directory/f'page{i}.k6s').read_bytes()
            for at in range(0,len(page),128):
                assert cmd(0x89,at,page[at:at+128])==b''
            assert result(0x8a,len(page))==len(page)
        assert result(0x8b)==0
        assert bytes(port.board.flash_data[0x19c000:0x200000])==bank
        assert bytes(port.board.flash_data[:0x19c000])==before[:0x19c000]
    before=bytes(port.board.flash_data)
    expected=dict(old)
    for e,row in zip(entries,report['operations']):
        s=row['slot']
        assert row['operation']=='replace'
        assert live.library_read(s,len(old[s]))==old[s]
        envelope=sign(dict(e,slot=s,_auto=True),live.serial_watermark()+1,None)
        assert live.mutate_library(envelope,baseline=True)['verified']
        expected[s]=envelope
        actual=bytes(port.board.flash_data[BASE:END])
        assert objects(actual)==expected
        extent=locations(actual)[s]
        assert extent[0]==(row['new_extent'][0]+2)*4096
        assert bytes(port.board.flash_data[:BASE])==before[:BASE]
        assert bytes(port.board.flash_data[END:])==before[END:]
    assert live.library_read(20,len(theme))==theme
    assert not live.status()['transmitting']
    assert len(live.screenshot())==1024
    print('Original backup booted intact; exact replacements verified;',len(old)-2,'retained objects unchanged')
    rollback=os.environ.get('K6_SIM_ROLLBACK')
    if fresh and rollback:
        previous=Path(rollback).read_bytes()
        assert digest(previous)=='324e153d451d5a39111e36de6af04492ae57e20f2b1505e1a0b3b6fb356c8450'
        assert image_build_id(previous)=='773cac6cbea9e419'
        after=bytes(port.board.flash_data)
        back=simulated_radio(previous,cable_only=True,spi_snapshot=after)
        monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=back.monotonic,sleep=back.sleep,time=time.time))
        oldlive=k6_live.LiveLink(back,timeout=3.0,initial_seq=1)
        assert oldlive.info()['build_id'].hex()=='773cac6cbea9e419'
        assert bytes(back.board.flash_data[BASE:END])==after[BASE:END]
        assert bytes(back.board.flash_data[0xf000:0x10000])==after[0xf000:0x10000]
        assert not oldlive.status()['transmitting']
        assert len(oldlive.screenshot())==1024
        print('Rollback candidate booted with updated SPI; no user-bank/calibration mutation; full rollback still unproven')
        if os.environ.get('K6_SIM_ROLLBACK_RESTORE')=='1':
            from k6_user_store_restore import restore
            # This subclass accepts only the in-process virtual board. Use the
            # actual old firmware's CPS writer and direct SPI inspection for
            # large readback (not a physical serial throughput benchmark).
            class RollbackCable(Cable):
                def read(self,a,n,**kw):
                    assert isinstance(self.port,SimulatedSerial)
                    return bytes(self.port.board.flash_data[a:a+n])
            cable=RollbackCable(back,log=lambda *_:None,timeout=3.0)
            assert cable.handshake(CABLE_HANDSHAKE,wait=3.0)
            assert cable.info()['protocol']==5
            print('rollback legacy restore started',flush=True)
            restore(cable,bytes.fromhex('773cac6cbea9e419'),raw,log=print)
            assert bytes(back.board.flash_data[BASE:END])==raw
            assert objects(back.board.flash_data[BASE:END])==old
            assert bytes(back.board.flash_data[:BASE])==after[:BASE]
            assert bytes(back.board.flash_data[END:])==after[END:]
            print('rollback restored exact archived user bank and all 29 objects',flush=True)
            # Model a power cycle; legacy END normally resets MCU.
            reboot=simulated_radio(previous,cable_only=True,spi_snapshot=bytes(back.board.flash_data))
            monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=reboot.monotonic,sleep=reboot.sleep,time=time.time))
            l=k6_live.LiveLink(reboot,timeout=3.0,initial_seq=1)
            assert l.info()['build_id'].hex()=='773cac6cbea9e419'
            assert bytes(reboot.board.flash_data[BASE:END])==raw
            assert bytes(reboot.board.flash_data[0xf000:0x10000])==full[0xf000:0x10000]
            assert not l.status()['transmitting']
            assert len(l.screenshot())==1024


def test_compiled_unified_bulk(simulated_radio,monkeypatch,tmp_path):
    import subprocess,hashlib
    import k6_live
    elf=os.environ.get('K6_SIM_UNIFIED_ELF')
    directory=os.environ.get('K6_SIM_UNIFIED_BANK')
    if not elf or not directory:pytest.skip('set exact unified-bulk ELF and bank')
    directory=Path(directory);r=json.loads((directory/'receipt.json').read_text())
    bank=(directory/'research-bank.bin').read_bytes()
    assert hashlib.sha256(bank).hexdigest()==r['bank_sha256']
    b=tmp_path/'emulator-only.bin'
    subprocess.run(['llvm-objcopy','-O','binary',elf,str(b)],check=True)
    image=b.read_bytes();assert image_build_id(image)==r['build_id']
    p=simulated_radio(image,cable_only=True,system_bank=bank)
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=p.monotonic,sleep=p.sleep,time=time.time))
    live=k6_live.LiveLink(p,timeout=3.0,initial_seq=1)
    assert live._bulk_supported() and live._unified_bulk
    before=bytes(p.board.flash_data)
    for rate,count in ((115200,4),(192000,16),(500000,128)):
        assert live._burst(0x19c000,count,rate,stream=count==128)==before[0x19c000:0x19c000+count*256]
        assert live.status()['transmitting'] is False
    assert live.read(0xb000,64)==before[0xb000:0xb040]
    assert live.read(0xf040,77)==before[0xf040:0xf040+77]
    with pytest.raises(InstallError,match='Unsupported'):
        live.request(k6_live.READ,0xb000)
    with pytest.raises(InstallError,match='Unsupported'):
        live.request(k6_live.BURST,1<<15)
    for count,rate in ((5,0),(17,1),(129,2),(1,3)):
        with pytest.raises(InstallError,match='Unsupported'):
            live.request(k6_live.BURST_LONG,(count<<15)|(rate<<23))
    assert bytes(p.board.flash_data)==before
    assert len(live.screenshot())==1024


def test_compiled_v2_only_remote_module(simulated_radio,monkeypatch,tmp_path):
    import subprocess
    import k6_live
    from k6_live_v2 import RUN_COOP,RUN_CANCEL,request_bytes_v2
    from k6_live_catalog_plan import catalog_inputs
    from k6_install import sign
    from k6_user_store_migrate import BASE,END,compact
    elf=os.environ.get('K6_SIM_V2_ELF')
    directory=os.environ.get('K6_SIM_V2_BANK')
    catalog=os.environ.get('K6_RESIDENT_CATALOG')
    if not all((elf,directory,catalog)):pytest.skip('set exact V2-only artifacts')
    directory=Path(directory);catalog=Path(catalog)
    receipt=json.loads((directory/'receipt.json').read_text())
    lock=json.loads((catalog/'research-catalog.json').read_text())
    entries,_=catalog_inputs(catalog,lock,expected_build=receipt['build_id'])
    surf=next(e for e in entries if e['id'].endswith('.surf'))
    image=sign(dict(surf,slot=0,_auto=True),1,None)
    binary=tmp_path/'emulator-only.bin'
    subprocess.run(['llvm-objcopy','-O','binary',elf,str(binary)],check=True)
    assert image_build_id(binary.read_bytes())==receipt['build_id']
    p=simulated_radio(binary.read_bytes(),cable_only=True,system_bank=(directory/'research-bank.bin').read_bytes())
    p.board.flash_data[BASE:END]=compact({0:image})[0]
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=p.monotonic,sleep=p.sleep,time=time.time))
    live=k6_live.LiveLink(p,timeout=3.0,initial_seq=1,wire_v2=True)
    assert 'v2_only' in live.capabilities()['features']
    old=k6_live.LiveLink(p,timeout=.15,initial_seq=50,wire_v2=False)
    with pytest.raises(k6_live.LiveUnavailable):old.status()
    assert not live.status()['transmitting']
    assert live.request_v2(0x70,0,bytes(range(128)))==bytes(range(128))
    # Malformed body must not dispatch an embedded command.
    p.write(b'FLXLV2'+request_bytes_v2(k6_live.TUNE,55,146520000)+b'\0')
    p.sleep(.15)
    before=live.status()
    assert live.request_v2(0x70,0,b'check')==b'check'
    assert live.status()['vfos']==before['vfos']
    token=b'12345678'
    live.request_v2(RUN_COOP,0x100,token)
    runseq=live.seq;live.track_ui_run(runseq)
    p.sleep(.7)
    assert 'module_ui' in live.capabilities()['features']
    screen=live.screenshot()
    assert len(screen)==1024 and any(screen)
    # Wrong-token cancel must not be acknowledged or terminate the run.
    p.write(request_bytes_v2(RUN_CANCEL,runseq,0,b'87654321'))
    p.sleep(.2)
    assert len(live.screenshot())==1024
    # Physical RX module UI uses the same V2 parser.
    live.virtual_key('EXIT')
    p.sleep(.5)
    frames=live.take_ui_run_events(runseq)
    deadline=p.monotonic()+4
    done=None
    while p.monotonic()<deadline and done is None:
        f=frames.pop(0) if frames else live._frame(deadline)
        if f and f[0]==k6_live.RUN_EVENT and f[1]==runseq and len(f[2])==11 and f[2][0]==1:done=f[2]
    assert done is not None and done[6]==1
    assert live.status()['standby_idle'] and not live.status()['transmitting']
    # All user commands except the deliberate V1 rejection use V2 framing.
    print('V2-only foreground + active SURF screenshot/key + wrong-token rejection passed')


def test_compiled_current_fourpack(simulated_radio,monkeypatch,tmp_path):
    import subprocess,hashlib
    import k6_live
    from k6_live_catalog_plan import catalog_inputs
    from k6_install import sign
    from k6_user_store_migrate import BASE,END,objects
    elf=os.environ.get('K6_SIM_FOURPACK_ELF')
    bankdir=os.environ.get('K6_SIM_FOURPACK_BANK')
    catdir=os.environ.get('K6_SIM_FOURPACK_CATALOG')
    if not all((elf,bankdir,catdir)):pytest.skip('set matching four-pack research artifacts')
    d=Path(bankdir);c=Path(catdir)
    r=json.loads((d/'receipt.json').read_text())
    lock=json.loads((c/'research-catalog.json').read_text())
    bank=(d/'research-bank.bin').read_bytes()
    assert hashlib.sha256(bank).hexdigest()==r['bank_sha256']==lock['bank_sha256']
    assert hashlib.sha256(Path(elf).read_bytes()).hexdigest()==lock['firmware_elf_sha256']
    entries,theme=catalog_inputs(c,lock,expected_build=r['build_id'])
    assert [e['level'] for e in entries]==[34,21,24] and theme[:4]==b'K6T\x09'
    b=tmp_path/'emu-only.bin'
    subprocess.run(['llvm-objcopy','-O','binary',elf,str(b)],check=True)
    image=b.read_bytes()
    assert len(image)<=122368 and image_build_id(image)==r['build_id']
    backup=os.environ.get('K6_SIM_FOURPACK_OLD_SPI')
    if backup:
        # Exact prior physical snapshot, no preinstalled system pages.
        old_spi=Path(backup).read_bytes()
        assert len(old_spi)==0x200000
        p=simulated_radio(image,cable_only=True,spi_snapshot=old_spi)
    else:
        p=simulated_radio(image,cable_only=True,system_bank=b"\xff"*0x64000)
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=p.monotonic,sleep=p.sleep,time=time.time))
    live=k6_live.LiveLink(p,timeout=3.0,initial_seq=1,wire_v2=True)
    from k6_live_system_provision import install
    before_system=bytes(p.board.flash_data)
    assert install(live,d)['verified']
    assert bytes(p.board.flash_data[:0x19c000])==before_system[:0x19c000]
    assert bytes(p.board.flash_data[0x19c000:])==bank
    caps=live.module_capabilities()
    assert caps['build_id']==r['build_id'] and caps['module_api_max']==34
    assert caps['scanner'] and caps['designer'] and caps['fsk_rx'] and caps['cable_only']
    assert not caps['ota'] and not caps['sotto']
    before=bytes(p.board.flash_data);expected=objects(before[BASE:END])
    # Choose genuinely vacant ordinary slots, keeping old objects untouched.
    slots=[i for i in list(range(9))+list(range(16,32)) if i not in expected][:3]
    assert len(slots)==3
    for slot,entry in zip(slots,entries):
        envelope=sign(dict(entry,slot=slot,_auto=True),live.serial_watermark()+1,None)
        assert live.mutate_library(envelope,baseline=True)['verified']
        expected[slot]=envelope
    assert objects(p.board.flash_data[BASE:END])==expected
    for slot,entry in zip(slots,entries):
        t=p.board.cycles
        p.board.key_events.extend([(t+96_000*1200,'EXIT',True),(t+96_000*1600,'EXIT',False)])
        run=live.run_module(slot,allow_higher_api=True,timeout=8)
        print('four-pack module',entry['id'],run)
        assert run['returned'] and run['result']>=0
        assert not live.status()['transmitting']
        p.sleep(.5)
    assert objects(p.board.flash_data[BASE:END])==expected
    assert bytes(p.board.flash_data[:BASE])==before[:BASE]
    assert bytes(p.board.flash_data[END:])==before[END:]
    assert len(live.screenshot())==1024


def test_compiled_extended_ids(simulated_radio,monkeypatch,tmp_path):
    import subprocess,struct
    import k6_live
    from modem import k6mod
    from k6_theme_package import pack
    from k6_user_store_migrate import BASE,END,compact,objects
    elf=os.environ.get('K6_SIM_EXTENDED_ELF')
    directory=os.environ.get('K6_SIM_EXTENDED_BANK')
    if not elf or not directory:pytest.skip('set exact extended-ID artifacts')
    directory=Path(directory)
    receipt=json.loads((directory/'receipt.json').read_text())
    build=bytes.fromhex(receipt['build_id'])
    b=tmp_path/'emu.bin'
    subprocess.run(['llvm-objcopy','-O','binary',elf,str(b)],check=True)
    image=b.read_bytes()
    assert len(image)<=122368 and image_build_id(image)==build.hex()
    p=simulated_radio(image,cable_only=True,system_bank=(directory/'research-bank.bin').read_bytes())
    existing={i:b'opaque'+bytes([i]) for i in range(32)}
    p.board.flash_data[BASE:END]=compact(existing)[0]
    monkeypatch.setattr(k6_live,'time',SimpleNamespace(monotonic=p.monotonic,sleep=p.sleep,time=time.time))
    live=k6_live.LiveLink(p,timeout=3,initial_seq=1,wire_v2=True)
    assert live.info()['slots']==255
    assert live.module_capabilities()['build_id']==build.hex()
    def result(cmd,arg=0,payload=b''):
        return struct.unpack('<i',live.request_v2(cmd,arg,payload))[0]
    def put(id,blob):
        assert result(0x8c,id,build)==0
        for at in range(0,len(blob),128):
            assert live.request_v2(0x89,at,blob[at:at+128])==b''
        return result(0x8a,len(blob))
    theme=pack('flux','Extended',v9_only=True)
    assert put(254,theme)==len(theme)
    for slot in (32,100,253):
        blob=k6mod.image(b'\x2a\x20\x70\x47',0,live.serial_watermark()+1,None,lib=slot,level=1)
        assert live.mutate_library(blob,baseline=True)['verified']
        existing[slot]=blob
        run=live.run_module(slot,timeout=5)
        assert run['returned'] and run['result']==42
    live.__dict__.pop('_library_directory',None)
    assert live.theme_at(254)==('Extended',theme)
    assert 254 in live.occupied_object_ids()
    assert objects(p.board.flash_data[BASE:END])=={**existing,254:theme}
    assert not live.status()['transmitting']
    assert len(live.screenshot())==1024
