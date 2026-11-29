"""Opt-in Inbox serial diagnostic: fixed message, owner and injection guards."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from k6_live import LiveLink, INBOX_TEST


C_PROBE = r"""
#define K6_INBOX_SERIAL_TEST 1
#include "k6_shared_resident_probe.c"
#include "k6_native_inbox_host.c"
int main(void) {
    k6sn_notice_t notice;
    if (k6_shared_probe_init() != 0) return 1;
    if (k6_inbox_status() != 0) return 2;
    if (k6_inbox_test_publish(0) != K6SN_E_INVALID) return 3;
    if (k6_inbox_test_publish(5) != K6SN_E_INVALID) return 4;
    if (k6_inbox_test_publish(1) != K6SN_OK) return 5;
    if (k6_inbox_status() != (1 | (1<<8))) return 6;
    if (k6_inbox_copy(0, &notice) != 0 ||
        notice.source != 4243 || notice.kind != K6SN_INBOX ||
        notice.action != K6SN_ACT_OPEN || notice.callsign[0] != 0 ||
        notice.length != 13 || notice.nonce != 1) return 7;
    if (k6_inbox_test_publish(1) != K6SN_DUPLICATE) return 8;
    if (k6_inbox_status() != (1 | (1<<8))) return 9;
    if (k6_inbox_local_action(notice.sequence, K6SN_ACT_ACK) != 0) return 10;
    if (k6_inbox_status() != 1) return 11;
    if (k6_inbox_test_publish(1) != K6SN_DUPLICATE) return 12;
    if (k6_inbox_status() != 1) return 13;
    if (k6_inbox_test_publish(2) != K6SN_OK ||
        k6_inbox_test_publish(3) != K6SN_OK ||
        k6_inbox_test_publish(4) != K6SN_OK) return 14;
    /* One reserved host slot: the fourth module notice replaces only
     * an ACKed entry, never a still-unread item. */
    if (k6_inbox_status() != (3 | (3<<8))) return 15;
    for (unsigned index=0; index<3; index++) {
        if (k6_inbox_copy(index, &notice) != 0 ||
            notice.text[12] != ('2' + index) ||
            notice.source != 4244 + index || notice.nonce != index+2) return 16;
    }
    if (k6_inbox_test_publish(1) != K6SN_E_FULL) return 19;
    if (k6_inbox_local_action(notice.sequence, K6SN_ACT_DISMISS) != 0) return 17;
    if (k6_inbox_status() != (2 | (2<<8))) return 18;
    return 0;
}
"""


def test_c_resident_fixed_notifications_and_local_lifecycle(tmp_path):
    cc = shutil.which("cc")
    if not cc:
        pytest.skip("no host C compiler")
    src = tmp_path / "probe.c"
    exe = tmp_path / "probe"
    src.write_text(C_PROBE)
    built = subprocess.run(
        [cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
         "-I", str(ROOT / "c/k6/mod"), str(src), "-o", str(exe)],
        text=True, capture_output=True, timeout=35)
    assert built.returncode == 0, built.stderr
    result = subprocess.run([str(exe)], capture_output=True, timeout=15)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)


@pytest.mark.parametrize("number", [1, 2, 3, 4])
def test_python_fixed_only_client(number):
    link = object.__new__(LiveLink)
    calls = []
    def request(cmd, arg):
        calls.append((cmd, arg))
        return b"\x00"
    link.request = request
    answer = link.inbox_test(number)
    assert calls == [(INBOX_TEST, number)]
    assert answer["result"] == "created"
    assert answer["message"] == f"SERIAL TEST {number}"
    assert not answer["transmits"] and not answer["spi_writes"]


def test_python_client_dedup_or_full_fails_closed():
    from k6_install import InstallError
    link = object.__new__(LiveLink)
    calls = []
    link.request = lambda cmd, arg: calls.append((cmd,arg)) or b"\x01"
    assert link.inbox_test(1)["result"] == "duplicate"
    link.request = lambda cmd, arg: b"\x02"
    with pytest.raises(InstallError, match="queue full"):
        link.inbox_test(2)
    link.request = lambda cmd,arg: b""
    with pytest.raises(InstallError, match="Malformed"):
        link.inbox_test(1)
    for invalid in (0, 5, -1, True, "2", None):
        with pytest.raises(ValueError, match="1..4"):
            link.inbox_test(invalid)


def test_test_only_compilation_gates_and_remote_ack_guard():
    script = (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()
    serial = (ROOT / "firmware/k6-aura/apply-inbox-serial-test.py").read_text()
    remote = (ROOT / "firmware/k6-aura/apply-remote-ui.py").read_text()
    resident = (ROOT / "c/k6/mod/k6_shared_resident_probe.c").read_text()
    publisher = (ROOT / "c/k6/mod/k6_inbox_serial_test.c").read_text()
    assert 'case "${K6_INBOX_SERIAL_TEST:-0}" in' in script
    assert 'K6_INBOX_SERIAL_TEST=1' in script or 'K6_INBOX_SERIAL_TEST' in script
    assert '--cfg k6_inbox_serial_test' in script
    assert 'apply-inbox-serial-test.py' in script
    assert "const INBOX_TEST:u8=0x87" in serial
    assert "k6_inbox_test_publish" in serial and "(1..=4).contains(&req.arg)" in serial
    assert "if !idle || app.power_save_is_asleep()" in serial
    assert "k6_inbox_test_publish" in publisher and "K6SN_INBOX" in publisher
    assert "K6SN_SYSTEM" not in publisher and "K6SN_ERROR" not in publisher
    assert "tx_on(" not in publisher and "fl_prog(" not in publisher
    assert "#ifdef K6_INBOX_SERIAL_TEST" in resident
    assert "self.mode == Mode::Inbox" in remote
    assert "matches!(key, KeyId::Menu | KeyId::Pound)" in remote
    subprocess.run(["sh", "-n", str(ROOT / "firmware/k6-aura/build-fd6818b.sh")], check=True)


def test_test_only_flag_refuses_standard_host_before_generating(tmp_path):
    import subprocess
    cmd = ROOT / "firmware/k6-aura/build-fd6818b.sh"
    result = subprocess.run(["sh", str(cmd)], cwd=ROOT, text=True,
        capture_output=True, timeout=30,
        env={**os.environ, "K6_NATIVE_INBOX":"0",
             "K6_INBOX_SERIAL_TEST":"1", "K6_LIVE_SERIAL":"1",
             "K6_REMOTE_UI":"1"})
    assert result.returncode != 0
    assert "Inbox serial diagnostic needs native Inbox" in result.stderr
