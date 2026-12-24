import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('xtal_trim', ROOT / 'firmware/k6-aura/apply-xtal-trim.py')
trim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trim)
TABLE = '''const XTAL_ADJUST_TABLE: [u32; 17] = [
    40, 35, 30, 25, 20, 15, 10, 5, 0, 5, 10, 15, 20, 25, 30, 35, 40,
];'''


def signed(s):
    v = [int(x) for x in s[s.index('= [') + 3:s.rindex(']')].split(',')]
    return [-x if i <= 8 else x for i, x in enumerate(v)]


def test_every_step_moves_by_the_trim():
    assert signed(trim.table(TABLE, -4)) == [x - 4 for x in signed(TABLE.replace(',\n]', ']'))]


def test_a_changed_table_is_refused():
    with pytest.raises(SystemExit):
        trim.table(TABLE.replace('35', '36'), -4)
