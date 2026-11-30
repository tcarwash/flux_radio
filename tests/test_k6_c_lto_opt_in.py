"""Fail-closed opt-in whole-C LTO on Cortex-M0, normal builds unchanged."""
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def test_compiler_mode_is_off_by_default_and_explicit():
    build=(ROOT/'tools/k6_build.sh').read_text()
    assert 'case "${K6_C_LTO:-0}" in' in build
    assert 'CFLAGS="$CFLAGS -flto=thin -DK6_C_LTO=1"' in build
    assert 'CFLAGS="$CFLAGS -flto=full -DK6_C_LTO=1"' in build
    assert 'K6_C_LTO must be 0, 1 (thin), or 2 (full)' in build

def test_native_inbox_c_owner_uses_same_lto_mode():
    py=(ROOT/'firmware/k6-aura/apply-native-inbox-build.py').read_text()
    assert "lto_mode = os.environ.get('K6_C_LTO', '0')" in py
    assert "['-flto=thin'] if lto_mode == '1'" in py
    assert "['-flto=full'] if lto_mode == '2'" in py
    assert "if lto_mode not in ('0', '1', '2')" in py

def test_naked_module_runner_keeps_textual_assembly_target():
    code=(ROOT/'c/k6/k6_mod.c').read_text()
    assert '#ifdef K6_C_LTO' in code
    assert '__attribute__((used, retain))' in code
    assert 'int km_run(void *arena, const k6_api_t *api)' in code
    assert code.index('__attribute__((used, retain))') < code.index('int km_run(void *arena')

def test_full_feature_builder_preserves_every_pack_and_is_offline():
    build=(ROOT/'tools/k6_inbox_c_lto_build.sh').read_text()
    for text in (
        'K6_C_LTO="${K6_C_LTO:-2}"',
        'K6_CONFIG_FSK="${K6_CONFIG_FSK:-1}"',
        'K6_RASTER_BOOT="${K6_RASTER_BOOT:-1}"',
        'K6_NATIVE_INBOX=1',
        'K6_INBOX_TIM17_PWM=1',
        'K6_INBOX_SERIAL_TEST="${K6_INBOX_SERIAL_TEST:-0}"',
        'K6_DESIGNER_SERVICE=1',
        'K6_MODE_REGISTRY=1',
        'K6_PACKET_MAILBOX=1',
        'K6_LEAN_TXDOG=1',
        'K6_FSK_RX_SERVICE=1',
        'K6_SOTTO_SERVICE=0',
        'K6_AURA_RESET_GENERATED=1',
        'Refusing reset of non-pinned/non-detached',
    ):
        assert text in build
    active='\n'.join(
        line for line in build.splitlines()
        if line.strip() and not line.lstrip().startswith('#')
    )
    assert '--port' not in active and ' flash ' not in active
    for path in ('tools/k6_build.sh',
                 'firmware/k6-aura/build-fd6818b.sh',
                 'tools/k6_inbox_c_lto_build.sh'):
        subprocess.run(['sh','-n',str(ROOT/path)],check=True)
