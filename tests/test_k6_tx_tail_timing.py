"""Research-source tests: shorten voice tail without touching CW element PA release."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

HERE=Path(__file__).resolve().parents[1]
PATCH=HERE/"firmware/k6-aura/apply-tx-tail-timing.py"
spec=spec_from_file_location("tail_lab",PATCH)
tail=module_from_spec(spec)
spec.loader.exec_module(tail)


@pytest.fixture
def src(tmp_path):
    app=tmp_path/"app"
    device=tmp_path/"device"
    app.mkdir()
    device.mkdir()
    (app/"mod.rs").write_text("""
const CW_SEMI_HANG_TICKS: u16 = 80;
const CW_FULL_HANG_TICKS: u16 = 12;
""")
    (device/"radio.rs").write_text("""
const SEND_TAIL_HOLD_MS: u32 = 300;
pub fn end_tx(&mut self, syst: &mut SYST) {
  self.fd6818.send_tail(syst, true);
  delay::ms(syst, SEND_TAIL_HOLD_MS);
  self.fd6818.send_tail(syst, false);
  self.enter_rx(syst);
}
""")
    return tmp_path


def test_defaults_and_idempotency(src):
    tail.apply(src)
    radio=(src/"device/radio.rs").read_text()
    app=(src/"app/mod.rs").read_text()
    assert "const SEND_TAIL_HOLD_MS: u32 = 60;" in radio
    assert "const CW_SEMI_HANG_TICKS: u16 = 30;" in app
    assert "const CW_FULL_HANG_TICKS: u16 = 6;" in app
    before=(radio,app)
    tail.apply(src)
    assert before==((src/"device/radio.rs").read_text(),(src/"app/mod.rs").read_text())


def test_timing_study_profiles(src):
    tail.apply(src,fm_tail=40,cw_full=100,cw_semi=500)
    assert "u32 = 40;" in (src/"device/radio.rs").read_text()
    assert "CW_FULL_HANG_TICKS: u16 = 10;" in (src/"app/mod.rs").read_text()
    assert "CW_SEMI_HANG_TICKS: u16 = 50;" in (src/"app/mod.rs").read_text()


@pytest.mark.parametrize("fm,full,semi",[(320,60,300),(60,301,300),(60,60,1201),(51,60,300),(60,-10,300)])
def test_bad_values_refused_without_writing(src,fm,full,semi):
    before=((src/"device/radio.rs").read_text(),(src/"app/mod.rs").read_text())
    with pytest.raises(ValueError):
        tail.apply(src,fm_tail=fm,cw_full=full,cw_semi=semi)
    assert before==((src/"device/radio.rs").read_text(),(src/"app/mod.rs").read_text())


def test_missing_constants_refuse(src):
    (src/"device/radio.rs").write_text("no tail in this radio")
    with pytest.raises(RuntimeError,match="SEND_TAIL_HOLD_MS"):
        tail.apply(src)


def test_voice_and_cw_use_different_radio_paths():
    # Anchors must remain valid when an upstream patch is updated:
    # ordinary FM release can have a tail; CW element release gates PA
    # before entering a hang interval.  These are separate operations.
    old=HERE/"firmware/k6-aura/build/aura-fd6818b-port/src"
    if not old.exists():
        pytest.skip("local Aura source overlay not populated")
    radio=(old/"device/radio.rs").read_text()
    tx=(old/"app/tx.rs").read_text()
    assert "self.fd6818.pa_off(syst);" in radio.split("pub fn cw_carrier_off",1)[1].split("}",1)[0]
    assert "app.radio.cw_carrier_off(syst);" in tx
    assert "app.radio.end_tx(syst);" in tx
    assert "app.radio.cw_key_off(syst);" in tx
    assert "app.cw_hang_ticks = match app.settings.bk_in" in tx
