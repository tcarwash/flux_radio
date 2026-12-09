"""Model-only tests execute the exact linked source, not a Python approximation."""
import sys
from pathlib import Path

def test_squelch_lab_is_reproducible_and_exposes_noise_tradeoff():
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"tools"))
    import flux_rx_squelch_lab as lab
    lib=lab.load_gate()
    low=lab.simulate(lib,floor=-125,threshold=-100,seconds=60,seed=1)
    high=lab.simulate(lib,floor=-95,threshold=-100,seconds=60,seed=1)
    signal=lab.simulate(lib,floor=-125,threshold=-100,seconds=60,
                        seed=1,signal_dbm=-95)
    assert low==lab.simulate(lib,floor=-125,threshold=-100,seconds=60,seed=1)
    assert low["open_events"]==0
    assert high["open_fraction"]>0.9
    assert signal["signal_open_fraction"]>0.75
    assert signal["synthetic_only"] is True
