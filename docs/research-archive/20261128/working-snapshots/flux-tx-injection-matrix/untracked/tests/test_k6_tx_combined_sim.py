"""Compiled combined TX research firmware: reported ABI and real KUL2 layout.

Unicorn-only. This uses a copied SPI backup and does not access or
change the physical K6 or transmit RF.
"""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_k6_capability_sim import simulated_radio
import k6_live
from k6_live import LiveLink


def test_combined_tx_firmware_capabilities_and_packed_spi(simulated_radio,monkeypatch):
    image=os.environ.get("K6_SIM_LIVE_IMAGE")
    backing=os.environ.get("K6_SIM_SPI_BACKUP")
    if not image or not backing:
        pytest.skip("set K6_SIM_LIVE_IMAGE and K6_SIM_SPI_BACKUP")
    blob=Path(backing).read_bytes()
    assert len(blob)==2*1024*1024
    port=simulated_radio(Path(image).read_bytes(),cable_only=True)
    port.board.flash_data[:]=blob
    monkeypatch.setattr(k6_live,"time",SimpleNamespace(
        monotonic=port.monotonic,sleep=port.sleep))
    link=LiveLink(port,timeout=3)
    before=link.status()
    caps=link.capabilities()["features"]
    module_caps=link.module_capabilities()
    info=link.info()
    assert info["protocol"]==5
    assert module_caps["module_api_max"]==26,module_caps
    assert module_caps["fsk_rx"] and module_caps["module_loader"]
    assert module_caps["cable_only"] and not module_caps["scanner"]
    assert {"lib_mutate","coop_cancel","ptt","module_caps"} <= set(caps)
    from k6_user_store_migrate import locations
    from k6_install import LIB_BASE
    directory=locations(blob[LIB_BASE:LIB_BASE+8192]+bytes(512*1024-8192))
    assert 23 in directory
    code_head=link.library_read(23,16)
    assert code_head==blob[LIB_BASE+directory[23][0]:LIB_BASE+directory[23][0]+16]
    assert code_head[:4]==b"K6M\x01"
    assert code_head[15]==23
    # No module execution in this test: verify only valid packed metadata.
    assert link.status()==before
    assert bytes(port.board.flash_data)==blob
