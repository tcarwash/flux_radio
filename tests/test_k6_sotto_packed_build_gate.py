"""Sotto resource profiles must link KUL2, not legacy 16 KiB physical slots."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def test_sotto_resources_compile_packed_c_lookup_without_writable_profile():
    shell=(ROOT/'tools/k6_build.sh').read_text()
    assert '[ "${K6_USER_STORE:-0}" = 1 ] || [ "${K6_SOTTO_RESOURCES:-0}" = 1 ]' in shell
    assert shell.index('CFLAGS="$CFLAGS -DKM_USER_STORE"') < shell.index('"$ROOT/c/k6/k6_lib.c"')
    lib=(ROOT/'c/k6/k6_lib.c').read_text()
    assert '#ifdef KM_USER_STORE' in lib
    assert 'return ku_locate_ro(fl,(unsigned)slot,addr,len);' in lib
    assert 'return 0;' in lib
    store=(ROOT/'c/k6/user_store.c').read_text()
    assert 'int ku_locate_ro(' in store
    # Opt-in resource profile must NOT silently select the writable Rust store UI.
    aura=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert 'if [ "${K6_USER_STORE:-0}" = 1 ]; then' in aura
    assert 'PACK_CFG="$PACK_CFG --cfg k6_user_store"' in aura


def test_voice_build_keeps_decimator_clock_flag_explicit():
    shell=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert 'K6_SOTTO_GP0_CLOCK_7500' in shell
    assert '--cfg k6_sotto_gp0_clock_7500' in shell


def test_repro_builder_is_isolated_and_explicitly_unflashable():
    s=(ROOT/'tools/k6_sotto_voice_repro_build.sh').read_text()
    for literal in ('flux-sotto-voice-build-*',
                    'K6_SOTTO_GP0_CLOCK_7500=1',
                    'K6_SOTTO_RESOURCES=1',
                    'K6_SOTTO_VOICE_CATALOG_LAB=1',
                    'K6_NATIVE_INBOX=0 K6_USER_STORE=0',
                    'safe_for_hardware_flash=False',
                    "grep -q '<ku_locate_ro>'"):
        assert literal in s
