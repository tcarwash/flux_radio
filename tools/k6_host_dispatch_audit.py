"""Fail closed if a generated host dispatcher inherits the wrong cfg."""
import re
import sys
from pathlib import Path

LIVE = '#[cfg(k6_live_serial)]'
LEGACY = '#[cfg(not(k6_no_legacy_host_runtime))]'


def audit(source, v2_only=False):
    lines = source.splitlines()
    for arm, required in (('LiveV2', LIVE), ('Live', LIVE),
                          ('Aura', LEGACY), ('Cable', LEGACY)):
        pattern = re.compile(r'^\s*Some\(cps::HostHandshake::' + arm + r'(?=[()])')
        hits = [i for i, line in enumerate(lines) if pattern.match(line)]
        if v2_only and arm=='Live':
            if hits:raise ValueError('V1 dispatcher in V2-only profile')
            continue
        if len(hits) != 1:
            raise ValueError(f'expected one {arm} dispatcher, got {len(hits)}')
        i = hits[0] - 1
        attrs = []
        while i >= 0 and lines[i].strip().startswith('#['):
            attrs.append(lines[i].strip())
            i -= 1
        if attrs != [required]:
            raise ValueError(f'{arm} dispatcher attributes {attrs!r}, expected {[required]!r}')


if __name__ == '__main__':
    audit(Path(sys.argv[1]).read_text(), len(sys.argv)>2 and sys.argv[2]=="1")
    print('Live/legacy dispatcher cfg audit passed')
