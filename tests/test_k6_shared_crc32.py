"""Verify resident and standalone CRC32 paths against Python's zlib."""
import ctypes
import random
import shutil
import subprocess
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
K6 = ROOT / 'c/k6'

@pytest.mark.parametrize('shared', [False, True])
def test_crc32_chunk_parity(tmp_path, shared):
    cc = shutil.which('cc')
    if not cc:
        pytest.skip('native C compiler required')
    wrapper = tmp_path / 'crc.c'
    wrapper.write_text('#include "crc32.h"\nuint32_t update(uint32_t c, const uint8_t *p, size_t n) { return k6_crc32(c,p,n); }\n')
    lib = tmp_path / 'crc.so'
    args = [cc, '-shared', '-fPIC', '-O2', '-I', str(K6)]
    if shared:
        args += ['-DK6_SHARED_CRC32', str(K6 / 'crc32.c')]
    subprocess.run(args + [str(wrapper), '-o', str(lib)], check=True)
    update = ctypes.CDLL(str(lib)).update
    update.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    update.restype = ctypes.c_uint32
    rng = random.Random(20261127)
    for length in (0, 1, 7, 47, 48, 49, 256, 2800, 8192):
        data = rng.randbytes(length)
        for seed in (0, 0xffffffff, 0x12345678):
            assert update(seed, data, len(data)) == zlib.crc32(data, seed)
            checksum = seed
            for start in range(0, len(data), 48):
                chunk = data[start:start+48]
                checksum = update(checksum, chunk, len(chunk))
            assert checksum == zlib.crc32(data, seed)
    assert update(0, b'123456789', 9) == 0xcbf43926
