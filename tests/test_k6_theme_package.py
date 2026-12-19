"""Cross-language K6T v10 compiled reader validation against the host codec."""
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from k6_feature_packs import encode_layer
from k6_theme_package import pack, unpack, migrate

@pytest.fixture(scope='module', params=['standalone', 'shared'])
def reader(tmp_path_factory, request):
    if not shutil.which('rustc'):
        pytest.skip('rustc required for device reader test')
    temp = tmp_path_factory.mktemp('k6t')
    path = temp / 'main.rs'
    source = ROOT / 'firmware/k6-aura/theme-reader.rs'
    path.write_text(f'#[path = "{source}"] mod theme_reader;\n' + '''
fn main() {
    let blob = std::fs::read(std::env::args().nth(1).unwrap()).unwrap();
    let mut read = |off: u16, dst: &mut [u8]| {
        if dst.len() > 48 { panic!("oversized read"); }
        let start = usize::from(off);
        if let Some(src) = blob.get(start..start+dst.len()) {
            dst.copy_from_slice(src); true
        } else { false }
    };
    let Some(t) = theme_reader::open(&mut read) else { std::process::exit(2); };
    let marker = t.marker.iter().fold(0u64, |acc, &b| (acc << 8) | u64::from(b));
    println!(
        "{} {} {} {} {} {} {} {} {} {} {}",
        t.flags, t.font, t.inset, t.meter, t.splash,
        t.has_battery as u8, t.has_font as u8, t.separate_names as u8,
        t.name_len, t.ext_ops, marker
    );
}
''')
    out = temp / 'reader'
    args = ['rustc', '--edition=2021', '-O', str(path), '-o', str(out)]
    if request.param == 'shared':
        cc = shutil.which('cc')
        if not cc:
            pytest.skip('native C compiler required for shared CRC')
        obj = temp / 'crc32.o'
        subprocess.run([cc, '-O2', '-c', str(ROOT / 'c/k6/crc32.c'), '-o', str(obj)], check=True)
        args += ['--cfg', 'k6_shared_crc32', '-C', f'link-arg={obj}']
    subprocess.run(args, check=True)
    return out

def check(reader, tmp_path, blob):
    path = tmp_path / 'test.k6t'
    path.write_bytes(blob)
    return subprocess.run([reader, path], capture_output=True)

def custom():
    a = bytearray(8192); b = bytearray(8192); c = bytearray(8192)
    a[128:256] = bytes([1]) * 128
    b[1024:1030] = bytes([1, 2, 1, 2, 1, 2])
    c[:] = bytes(i % 3 for i in range(8192))
    return ('custom-11-0000000000000000-1231-mf8f8f8f8f8f8f8f88888888888f8-b'
            + '800000' * 40 + '-l' + '.'.join(map(encode_layer, (a, b, c))))

@pytest.mark.parametrize('token', ['flux', 'classic', 'minimal', custom()])
def test_device_reader(reader, tmp_path, token):
    blob = pack(token)
    assert blob[:4] == b'K6T\n'
    canonical = unpack(blob)
    assert pack(canonical) == blob
    result = check(reader, tmp_path, blob)
    assert result.returncode == 0, result.stderr
    vals = [int(x) for x in result.stdout.decode().split()]
    assert len(vals) == 11
    flags, font, inset, meter, splash, has_bat, has_font, sep_names, name_len, ext_ops, _marker = vals
    assert flags == blob[12]
    assert font == blob[13]
    assert inset == blob[14]
    assert meter == blob[15]
    assert splash == blob[16]
    assert has_bat == blob[17]
    assert has_font == blob[18]
    assert sep_names == blob[19]
    assert name_len == blob[20]
    assert ext_ops == blob[21]

def test_corruption(reader, tmp_path):
    blob = pack(custom())
    for i in (0, 3, 4, 6, 7, 8, 12, 27, len(blob) - 1):
        broken = bytearray(blob); broken[i] ^= 1
        with pytest.raises(ValueError):
            unpack(bytes(broken))
        assert check(reader, tmp_path, broken).returncode == 2
    for end in (0, 11, 12, 30, len(blob) - 1):
        assert check(reader, tmp_path, blob[:end]).returncode == 2

def test_valid_crc_invalid_structure(reader, tmp_path):
    blob = bytearray(pack('flux'))
    for offset, value in [(12, 4), (13, 2), (16, 4), (17, 2), (18, 2), (19, 2), (20, 15), (21, 17)]:
        broken = bytearray(blob); broken[offset] = value
        struct.pack_into('<I', broken, 8, zlib.crc32(broken[12:]))
        with pytest.raises(ValueError):
            unpack(bytes(broken))
        assert check(reader, tmp_path, broken).returncode == 2

@pytest.mark.parametrize('token', [
    'custom-11-0000000000000000-w' + bytes([0, 0, 0, 0, 40, 1, 0, 8, 2, 0, 32, 0, 109, 0, 0]).hex(),
    'custom-11-0000000000000000-w' + (bytes([0, 0, 0, 0, 8, 1, 0, 40, 2, 0, 32, 0, 109, 0, 0]) + bytes([16, 0, 57, 0, 72, 0, 2, 0, 62, 0] + [2, 0, 12, 0, 2, 8, 44, 0, 2, 18] * 2) + bytes(5)).hex(),
])
def test_legacy_migration(reader, tmp_path, token):
    blob = pack(token)
    assert blob[:4] == b'K6T\n'
    assert unpack(blob) == migrate(token)
    assert check(reader, tmp_path, blob).returncode == 0
    old = bytearray(blob); old[3] = 3
    assert check(reader, tmp_path, old).returncode == 2

def test_flat_v10(reader, tmp_path):
    token = migrate('flux')
    blob = pack(token)
    assert blob[:4] == b'K6T\n'
    assert unpack(blob) == token
    # FLAT_OFF is 3312 in K6T v10.
    for index, value in [(0, 32), (1, 127), (3, 3), (4, 2), (5, 0)]:
        bad = bytearray(blob); bad[3312 + index] = value
        struct.pack_into('<I', bad, 8, zlib.crc32(bad[12:]))
        with pytest.raises(ValueError):
            unpack(bad)
        assert check(reader, tmp_path, bad).returncode == 2

def test_custom_font(reader, tmp_path):
    token = migrate('flux')
    head, raw = token.rsplit('-w', 1)
    raw = bytearray.fromhex(raw)
    for i in range(0, len(raw), 5):
        if raw[i] == 8:
            raw[i + 3] = 2
    with pytest.raises(ValueError):
        pack(head + '-w' + raw.hex())
    token = head + '-f' + (bytes([0x7e]) * 132).hex() + '-w' + raw.hex()
    blob = pack(token)
    assert unpack(blob) == token
    assert check(reader, tmp_path, blob).returncode == 0
    # FONT_OFF is 1132 in K6T v10.
    bad = bytearray(blob); bad[1132:1144] = bytes(12)
    struct.pack_into('<I', bad, 8, zlib.crc32(bad[12:]))
    with pytest.raises(ValueError):
        unpack(bad)
    assert check(reader, tmp_path, bad).returncode == 2

def test_separate_memory_names(reader, tmp_path):
    from k6_feature_packs import theme_widgets
    token = migrate('flux')
    raw = theme_widgets(token) + bytes([32, 44, 18, 0, 0, 33, 44, 50, 0, 0])
    token = token.rsplit('-w', 1)[0] + '-w' + raw.hex()
    for name in (None, 'Memory layout'):
        blob = pack(token, name)
        assert blob[:4] == b'K6T\n'
        assert unpack(blob, include_name=True) == (token, name or '')
        assert check(reader, tmp_path, blob).returncode == 0
    bad = bytearray(raw); bad[-5] = 32
    with pytest.raises(ValueError):
        pack(token.rsplit('-w', 1)[0] + '-w' + bad.hex())
