"""Read-only resident VFO badge integration: C invariants and isolated overlay.

Full-board LCD pixels are checked separately by
tools/k6_shared_vfo_badge_sim.py against the linked optional image.
"""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_shared_vfo_badge_probe import apply,ANCHOR,BADGE


def test_badge_overlay_rejects_normal_tree():
    with pytest.raises(ValueError,match="isolated"):
        apply(ROOT/"firmware/k6-aura/build/aura-fd6818b-port")
    assert "draw_status_bar(lcd, app)" in ANCHOR
    assert BADGE.count("K6_SHARED_VFO_BADGE_BEGIN")==1
    assert BADGE.count("k6_shared_vfo_unread() != 0") == 1
    assert 'Text::new("!"' in BADGE
    assert "k6_designer" not in BADGE
    # The opt-in badge must leave the default UI and module callback table
    # untouched; it is only inserted in the factory standby renderer.
    code=(ROOT/"tools/k6_shared_vfo_badge_probe.py").read_text()
    assert 'src/ui/standby.rs' in code
    assert 'src/app/pager.rs' in code
    assert "k6_shared_probe_init" in code


def test_c_unread_adapter_never_acks_or_mutates_queue(tmp_path):
    if not shutil.which("cc"):
        pytest.skip("native C compiler unavailable")
    snippet=r'''
#include "k6_shared_host_events.h"
k6ss_bus_t K6_SHARED_RESIDENT;
#include "k6_shared_vfo_readout.c"
int main(void) {
    uint32_t sequence=0;
    uint8_t intent=0;
    if (k6ss_init(&K6_SHARED_RESIDENT,0,0)!=0) return 1;
    if (k6_shared_vfo_unread()!=0) return 2;
    if (k6ss_publish_host_event(&K6_SHARED_RESIDENT,100,
                                K6HE_LOW_BATTERY,1,&sequence)!=0) return 3;
    if (k6_shared_vfo_unread()!=1) return 4;
    /* Reading must have no side effects on the C owner or packet mailbox. */
    if (k6_shared_vfo_unread()!=1 || K6_SHARED_RESIDENT.notifications.count!=1)
        return 5;
    if (K6_SHARED_RESIDENT.packets.tx.state!=0) return 6;
    if (k6sn_user_action(&K6_SHARED_RESIDENT.notifications,sequence,
                         K6SN_ACT_ACK,0,&intent)!=K6SN_E_GESTURE) return 7;
    if (k6_shared_vfo_unread()!=1) return 8;
    if (k6sn_user_action(&K6_SHARED_RESIDENT.notifications,sequence,
                         K6SN_ACT_ACK,1,&intent)!=K6SN_OK) return 9;
    if (k6_shared_vfo_unread()!=0 || intent!=K6SN_ACT_ACK) return 10;
    return 0;
}
'''
    src=tmp_path/"status.c"
    exe=tmp_path/"status"
    src.write_text(snippet)
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror",
                    "-I",str(ROOT/"c/k6/mod"),str(src),"-o",str(exe)],
                   check=True,capture_output=True,timeout=25)
    subprocess.run([str(exe)],check=True,capture_output=True,timeout=10)


def test_vfo_only_indicator_has_no_radio_actions():
    c=(ROOT/"c/k6/mod/k6_shared_vfo_readout.c").read_text()
    # Badge reflects the policy-filtered VFO sink, not every quiet INFO.
    assert "k6ne_unread_vfo(&K6_SHARED_RESIDENT.notifications)" in c
    for forbidden in ("tx_on(", "tx_off(", "gpio", "spi_write",
                      "k6sn_user_action(", "k6sn_publish(", "k6mb_rx_put("):
        assert forbidden not in c
