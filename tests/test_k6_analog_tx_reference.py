"""Signal-theory TX targets only; these tests never transmit RF."""
import numpy as np
import pytest

from sim.k6emu.analog_tx_reference import (
    am_baseband, usb_baseband, cw_baseband, tone_sidebands, demo
)


def test_am_full_carrier_and_recoverable_envelope():
    fs=16000; n=4096; tone=1000
    x=np.cos(2*np.pi*tone*np.arange(n)/fs)
    am=am_baseband(x,0.8)
    np.testing.assert_allclose((np.abs(am)-1)/0.8,x,atol=1e-12)
    assert np.max(abs(am))==pytest.approx(1.8)
    assert np.min(abs(am))==pytest.approx(0.2)
    sb=tone_sidebands(am,fs,tone)
    assert sb['carrier']==pytest.approx(1.0,abs=1e-10)
    assert sb['usb']==pytest.approx(0.4,abs=1e-10)
    assert sb['lsb']==pytest.approx(0.4,abs=1e-10)


def test_usb_has_upper_sideband_and_no_carrier_or_lower_sideband():
    fs=16000;n=4096;tone=750
    # A single analytic tone has constant envelope even in SSB; two
    # different tones demonstrate the variable envelope of voice-like SSB.
    x=(0.6*np.cos(2*np.pi*tone*np.arange(n)/fs)
       +0.25*np.cos(4*np.pi*tone*np.arange(n)/fs))
    z=usb_baseband(x)
    np.testing.assert_allclose(np.real(z),x,atol=1e-12)
    sb=tone_sidebands(z,fs,tone)
    assert sb['carrier']<1e-12
    assert sb['usb']==pytest.approx(.6,abs=1e-10)
    assert sb['lsb']<1e-12
    assert demo()['hardware_rf_transmission'] is False
    # A pure FM phase modulator, unlike this IQ signal, has unit amplitude.
    assert np.std(abs(z))>0.1
    fm=np.exp(1j*0.3*np.sin(2*np.pi*tone*np.arange(n)/fs))
    np.testing.assert_allclose(abs(fm),1.0,atol=1e-12)


def test_cw_envelope_ramps_and_never_keys_without_input():
    gates=np.r_[np.zeros(64),np.ones(128),np.zeros(40),np.ones(128),np.zeros(64)]
    cw=cw_baseband(gates,ramp_samples=16)
    assert np.min(abs(cw))==0
    assert np.max(abs(cw))==1
    assert 0<abs(cw[64])<abs(cw[72])<1
    assert 0<abs(cw[191])<abs(cw[184])<1
    assert not np.any(abs(cw[:64]))
    assert not np.any(abs(cw[192:232]))
    assert np.max(abs(cw))<=1.0
    assert not np.any(cw_baseband(np.zeros(128)))


@pytest.mark.parametrize('bad', [[],[float('nan')],[1.1],[[0.1,0.2]]])
def test_rejects_invalid_audio(bad):
    with pytest.raises(ValueError):
        am_baseband(bad)
    with pytest.raises(ValueError):
        usb_baseband(bad)


def test_rejects_invalid_tx_modulation_profiles():
    with pytest.raises(ValueError): am_baseband([0],1.5)
    with pytest.raises(ValueError): am_baseband([0],float('nan'))
    with pytest.raises(ValueError): cw_baseband([1,0.5,1])
    with pytest.raises(ValueError): cw_baseband([0,1],-1)
