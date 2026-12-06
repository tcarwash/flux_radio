"""Host-only signal generation and strict AIOC matching; never touch hardware."""
import importlib.util
from pathlib import Path
import sys
import wave
import numpy as np
import pytest

TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
from k6_aioc_gp0_sweep import render_wav
from k6_gp0_pga_one_radio_smoke import aioc_playback_device

def test_sine_generation_has_correct_frequency_and_amplitude(tmp_path,monkeypatch):
    import k6_aioc_gp0_sweep as m
    monkeypatch.setattr(m,'WAV_SEC',1)
    path=tmp_path/'tone.wav'
    digest=render_wav(path,1000.,-12.)
    assert len(digest)==64
    with wave.open(str(path),'rb') as w:
        assert (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes())==(1,2,48000,48000)
        data=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(float)/32767
    assert abs(float(np.max(np.abs(data)))-10**(-12/20))<.0002
    # Phase changes from floating point are immaterial; coherent FFT is stable.
    assert int(np.argmax(np.abs(np.fft.rfft(data))))==1000
    assert render_wav(path,1000.,-12.)==digest
    with pytest.raises(FileExistsError): render_wav(path,1000.,-6.)

def test_digital_silence_and_level_gate(tmp_path,monkeypatch):
    import k6_aioc_gp0_sweep as m
    monkeypatch.setattr(m,'WAV_SEC',1)
    path=tmp_path/'silence.wav'
    render_wav(path,500.,-12.,silence=True)
    with wave.open(str(path),'rb') as w:
        assert not np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').any()
    with pytest.raises(ValueError): render_wav(tmp_path/'bad.wav',500.,0.)

def test_hardware_audio_card_is_discovered_by_usb_serial_and_interface(tmp_path):
    usb=tmp_path/'usb'/'1-9.4'; usb.mkdir(parents=True)
    for key,value in [('idVendor','1209'),('idProduct','7388'),('serial','e6af84bd')]:
        (usb/key).write_text(value)
    tty_root=tmp_path/'tty'; (tty_root/'ttyACM1').mkdir(parents=True)
    iface=usb/'1-9.4:1.4'; iface.mkdir()
    (tty_root/'ttyACM1'/'device').symlink_to(iface)
    serial_port=tmp_path/'aioc-port'; serial_port.symlink_to(tmp_path/'ttyACM1')
    # serial port resolve => tty class node; test uses device path only
    sound=tmp_path/'sound';(sound/'card3').mkdir(parents=True)
    audio_iface=usb/'1-9.4:1.0';audio_iface.mkdir()
    (sound/'card3'/'device').symlink_to(audio_iface)
    (sound/'card3'/'id').write_text('AllInOneCable')
    # Build actual /dev-style tty device symlink with name ttyACM1 and class root
    dev=tmp_path/'dev';dev.mkdir();(dev/'ttyACM1').write_bytes(b'')
    assert aioc_playback_device(str(dev/'ttyACM1'),sound_root=sound,tty_root=tty_root)=='plughw:3,0'
    (usb/'serial').write_text('unknown')
    with pytest.raises(RuntimeError): aioc_playback_device(str(dev/'ttyACM1'),sound_root=sound,tty_root=tty_root)

def test_global_tone_fit_does_not_choose_false_2800hz_lobe():
    from k6_gp0_pga_aioc_compare import measure
    fs=92889.0
    idx=np.arange(4096)
    rng=np.random.default_rng(88231)
    counts=(32+.68*np.sin(2*np.pi*2800*idx/fs+1.1)
            +rng.normal(size=len(idx))*1.25)
    # Preserve the original sample indices, leaving one actual RF packet gap.
    ok=np.ones(len(idx),dtype=bool);ok[29*48:30*48]=False
    fit=measure(idx[ok],counts[ok],known_tone_hz=2800.)
    assert abs(fit['raw_inferred_gp0_groups_hz']-fs)<220
    assert .54<fit['peak_tone_counts']<.85
    assert fit['coherent_tone_snr_db']>-12

def test_rust_replay_never_invents_missing_raw_samples():
    from k6_aioc_gp0_rust_replay import longest_common
    a=np.arange(4096,dtype=np.int32)
    b=np.concatenate([a[:1392],a[1440:]])
    c=longest_common([a,b])
    assert c[0]==1440 and c[-1]==4095 and len(c)==2656
    with pytest.raises(ValueError):longest_common([a,a[::2]])


def test_early_rf_cutoff_is_distinguished_from_crc_decoder_loss(tmp_path):
    from k6_aioc_gp0_sweep import rf_activity
    rng=np.random.default_rng(9333)
    for end,expected in [(18,False),(11,True)]:
        data=(rng.normal(0,.01,2900)+1j*rng.normal(0,.01,2900)).astype('<c8')
        data[100:end*100]+=np.complex64(.5)
        path=tmp_path/f'rf_{end}.c64';data.tofile(path)
        report=rf_activity(path,rate=100,minimum_nominal_final_second=15)
        assert report['rf_ended_early']==expected
        assert report['active_start_second']==1
        assert report['active_last_second']==end-1
