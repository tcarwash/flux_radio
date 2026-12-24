"""The sotto-tx feature pack: resolution, the module and its tables, and what goes in the library."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT)]
import k6_install                                                              # noqa: E402
import k6_sotto_module                                                         # noqa: E402
from k6_feature_packs import DEFAULT, for_target, resolve                      # noqa: E402
from k6_module_resources import AUTO_SLOT_MARKER_BYTES                            # noqa: E402
from k6_pack_build import assemble                                             # noqa: E402
from k6_pack_install import PackError, data_entries, library_data, verify_pack  # noqa: E402
from k6_pack_policy import POLICY, gate_environment, validate                  # noqa: E402

SPEC = json.loads(DEFAULT.read_text())
GATES = json.loads(POLICY.read_text())
ARENA, LCD_STACK, SCRATCH = 12800, 1040, 928 + 156                             # sl_engine_t and the pitch history


def test_pack_brings_ssb_and_the_mode():
    validate(SPEC, GATES)
    plan = resolve(SPEC, ['sotto-tx'])
    assert plan['packs'] == ['base', 'ssb', 'sotto-tx'] and plan['modules'] == ['ssb_usb', 'sotto_voice']
    assert gate_environment(plan, GATES)['K6_SOTTO_MODE'] == '1'
    assert gate_environment(resolve(SPEC, ['ssb']), GATES)['K6_SOTTO_MODE'] == '0'


@pytest.fixture(scope='module')
def pack(tmp_path_factory):
    folder = tmp_path_factory.mktemp('pack')
    (folder / 'input.bin').write_bytes(b'firmware-test-fixture')
    lock = assemble(for_target(resolve(SPEC, ['sotto-tx']), 'fd6818'), folder / 'pack', folder / 'input.bin')
    return folder / 'pack', lock


def test_module_fits_the_everyday_firmwares_memory(pack):
    folder, lock = pack
    module = lock['modules'][-1]
    entry = json.loads((folder / 'modules/sotto_voice/manifest.json').read_text())['library'][0]
    assert (entry['name'], module['api_level']) == ('SOTTO', 7)                # what the mode looks for
    assert 16 + (folder / module['path']).stat().st_size + AUTO_SLOT_MARKER_BYTES + 8 + SCRATCH + LCD_STACK <= ARENA


def test_tables_are_the_encoders(pack):
    folder, lock = pack
    rows = library_data(lock)
    parts = [(folder / r['path']).read_bytes() for r in rows]
    assert [r['slot'] for r in rows] == [13, 14, 15] and [p[:4] for p in parts] == [b'KSV1', b'KSV2', b'KSV3']
    assert all(len(p) <= 4 + 12480 for p in parts)                             # a cable install goes through the arena
    joined = b''.join(p[4:] for p in parts)
    assert joined[:30720] == k6_sotto_module.codebook() and joined[30720:30724] == b'K6SC'
    assert verify_pack(folder, SPEC, require_attested=False, target='fd6818')


def test_tables_go_in_once_and_never_over_someone_elses_data(pack):
    folder, lock = pack
    library = {}
    read = lambda _cable, slot, n: library.get(slot, b'').ljust(n, b'\xff')[:n]
    entries = data_entries(None, folder, lock, read)
    assert [(e['slot'], e['kind']) for e in entries] == [(13, 'cards'), (14, 'cards'), (15, 'cards')]
    for e in entries:
        library[e['slot']] = k6_install.sign(e, 5, None)
    assert data_entries(None, folder, lock, read) == []
    library[14] = library[14][:200] + b'\0' + library[14][201:]                # an older or damaged table
    library[15] = k6_install.k6mod.image(b'K6SC' + bytes(100), 0, 1, None, lib=15, cards=True)       # the lab build's deck
    assert [e['slot'] for e in data_entries(None, folder, lock, read)] == [14, 15]
    library[13] = k6_install.k6mod.image(b'K6CD' + bytes(100), 0, 1, None, lib=13, cards=True)
    with pytest.raises(PackError, match='slot 13 is in use'):
        data_entries(None, folder, lock, read)
