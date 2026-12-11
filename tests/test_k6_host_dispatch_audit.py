from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from k6_host_dispatch_audit import audit, LIVE, LEGACY

SOURCE = f"""
    {LIVE}
    Some(cps::HostHandshake::LiveV2) => dispatch_v2(),
    {LIVE}
    Some(cps::HostHandshake::Live(req)) => dispatch(req),
    {LEGACY}
    Some(cps::HostHandshake::Aura) => {{ legacy(); }}
    {LEGACY}
    Some(cps::HostHandshake::Cable) if idle => {{ cable(); }}
"""

def test_correct_dispatch():
    audit(SOURCE)

@pytest.mark.parametrize('source', [
    SOURCE.replace(LEGACY, '', 1).replace(LIVE, LEGACY + '\n' + LIVE, 1),
    SOURCE.replace(LIVE, '', 1),
    SOURCE.replace('LiveV2', 'Live'),
    SOURCE.replace(LEGACY, '', 1),
])
def test_bad_dispatch(source):
    with pytest.raises(ValueError):
        audit(source)


def test_v2_only_dispatch():
    source=SOURCE.replace(f'    {LIVE}\n    Some(cps::HostHandshake::Live(req)) => dispatch(req),\n','')
    audit(source,v2_only=True)
    with pytest.raises(ValueError,match='V1 dispatcher'):
        audit(SOURCE,v2_only=True)
