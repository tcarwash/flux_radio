"""Verify dedicated voice-lab RAM patch is guarded and protocol preserving."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_only_opt_in_blowfang_voice_image_can_use_ram_lab():
    build=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    script=(ROOT/'firmware/k6-aura/apply-sotto-voice-ram-lab.py').read_text()
    assert 'case "${K6_SOTTO_VOICE_RAM_LAB:-0}" in' in build
    assert '"${K6_NATIVE_INBOX:-0}" = 0' in build
    assert '*,blowfang-host,*)' in build
    assert 'RAM0=1, MIC/Packet API' in build
    assert '--cfg k6_sotto_voice_ram_lab' in build
    assert 'init_voice_lab_packet_bus()' in script
    assert 'size_of::<K6MbBus>() == 708' in script
    assert 'RX_RING_CAP' not in script
    assert 'MODULE_PAGE_BUFFER_STORAGE' not in script

def test_disabled_modes_are_inaccessible_in_blowfang_launcher():
    launcher=(ROOT/'firmware/k6-aura/build/aura-fd6818b-port/src/app/launcher.rs').read_text()
    assert launcher.count('#[cfg(not(feature = "blowfang-host"))]\n    Spectrum,')==1
    assert launcher.count('#[cfg(not(feature = "blowfang-host"))]\n    Satellite,')==1
