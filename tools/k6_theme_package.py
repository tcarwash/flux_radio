#!/usr/bin/env python3
"""Offline, data-only K6T package codec. No radio writes or executable K6M wrapping.

Default `pack()` emits compiled K6T v10 (`K6T\\x0a`): pre-composited ST7565
page-major VFO A/B base frames, pre-rendered 13-step S-meter sprite atlas,
pre-baked splash/battery/digit bitmaps, normalized flat widget ops, optional
extended SPI-page complex-widget ops, and a compact lossless source trailer so
`unpack()` round-trips canonical Designer tokens from v1..v10 seamlessly.
"""
import argparse
import struct
import unicodedata
import zlib
from pathlib import Path
from k6_feature_packs import (
    THEME_EDITOR_PRESETS,
    validate_theme,
    theme_layout,
    theme_meter_bitmap,
    theme_battery,
    theme_layers,
    theme_logo,
    encode_layer,
    decode_layer,
    theme_widgets,
    validate_widgets,
)

# Distinct magic deliberately fails old module loaders. Little endian.
HEADER = struct.Struct('<4sHBBI')  # magic/version, payload length, target, reserved, CRC32
MAGIC = b'K6T\x01'
MAGIC_V10 = b'K6T\x0a'
LEGACY_MAGICS = (
    MAGIC,
    b'K6T\x02',
    b'K6T\x03',
    b'K6T\x04',
    b'K6T\x05',
    b'K6T\x06',
    b'K6T\x07',
    b'K6T\x08',
    b'K6T\x09',
)
ALL_MAGICS = LEGACY_MAGICS + (MAGIC_V10,)
DEVICE_MAGICS = (b'K6T\x06', b'K6T\x07', b'K6T\x08', b'K6T\x09', MAGIC_V10)
TARGET = 1  # FD6818B 128x64
MAX_BYTES = 8192
LAYER = struct.Struct('<BH')  # encoding (0 blank, 1 sparse, 2 packed), length

# Fixed blob offsets in compiled K6T v10 (including 12-byte outer HEADER).
V10_META_OFF = 12       # 10 B: flags,font,inset,meter,splash,has_batt,has_font,sep_names,name_len,ext_ops
V10_NAME_OFF = 22       # 14 B: zero-padded ASCII display name
V10_MARKER_OFF = 36     #  8 B: 7x8 custom active-VFO marker
V10_SPLASH_OFF = 44     # 32 B: 16x16 pre-baked splash icon
V10_BATTERY_OFF = 76    # 120 B: 5 * 24 B (17x8) battery frames
V10_METER_OFF = 196     # 936 B: 13 * 72 B (65x8) pre-rendered S-meter/mic frames (levels 1..13)
V10_FONT_OFF = 1132     # 132 B: 11 * 12 B (8x12) custom digit glyphs
V10_FRAME_A_OFF = 1264  # 1024 B: ST7565 page-major composited background + VFO A cursor
V10_FRAME_B_OFF = 2288  # 1024 B: ST7565 page-major composited background + VFO B cursor
V10_FLAT_OFF = 3312     # 170 B: 34 * 5 B flat widget records (32 active if sep_names == 0)
V10_EXT_OFF = 3482      # ext_ops * 6 B optional complex SPI-page widget records
V10_COMPILED_BODY = V10_EXT_OFF - HEADER.size  # 3470 B

DIAMOND_LOGO = [
    0x0000, 0x0780, 0x0840, 0x103C,
    0x1002, 0x33E2, 0x4202, 0x4204,
    0x4384, 0x4202, 0x2202, 0x1204,
    0x1004, 0x0878, 0x0C80, 0x0300,
]

ANTENNA_LOGO = [
    0x2928, 0x4FE4, 0x2928, 0x0100,
    0x0280, 0x0540, 0x0640, 0x0540,
    0x04C0, 0x0540, 0x0640, 0x0540,
    0x04C0, 0x0540, 0x0640, 0x0920,
]


def split_mode(source, x, y, flags=0):
    # Default compact row. Optional mutually exclusive CW/repeater hints share
    # an anchor; tone, offset and reverse retain their own independent slots.
    start = 15 if source == 9 else 22
    positions = [
        (source, 0), (start, 13), (start + 1, 30), (start + 2, 55),
        (start + 3, 60), (start + 4, 77), (start + 5, 83), (start + 6, 83),
    ]
    return bytes(v for sid, dx in positions for v in (sid, x + dx, y, 0, flags))


def migrate(theme):
    theme = THEME_EDITOR_PRESETS.get(theme, theme)
    validate_theme(theme)
    old = theme_widgets(theme)
    if old and len(old) in (160, 170):
        return theme
    if old and len(old) == 145:
        raw = old + bytes([29, 0, 0, 0, 0, 30, 84, 0, 0, 0, 31, 99, 0, 0, 0])
        return validate_theme(theme.rsplit('-w', 1)[0] + '-w' + raw.hex())
    if old and len(old) == 75:
        raw = bytearray()
        for i in range(0, 75, 5):
            source, x, y, f, flags = old[i:i + 5]
            if source in (9, 14):
                raw.extend(split_mode(source, x, y, flags))
            else:
                raw.extend((source, x, y, f, flags))
        return migrate(theme.rsplit('-w', 1)[0] + '-w' + raw.hex())
    font, inset, _, _ = theme_layout(theme)
    g = old[:15] if old else bytes([0, 0, 0, 0, 8, 0, 0, 40, 0, 0, 32, 0, 109, 0, 0])
    c = (
        old[15:45]
        if old and len(old) == 50
        else bytes([16, 0, 57, 0, 109, 0, 2, 0, 62, 0] + [2, 0, 12, 0, 2, 8, 44, 0, 2, 18] * 2)
    )
    raw = bytearray()
    for i in range(15):
        parent = 0 if i < 3 else 3 if i < 5 else 1 if i < 10 else 2
        f = 0
        if i in (8, 13):
            f = font if g[parent * 3 + 2] == 0 else g[parent * 3 + 2] - 1
        x, y = c[i * 2], c[i * 2 + 1] + g[parent * 3 + 1]
        if i in (8, 13):
            # Legacy compact was right-aligned inside the 82 pixel slot.
            x = max(0, x + (28 if f else 0) - inset)
        if i in (9, 14):
            raw.extend(split_mode(i, x, y))
        else:
            raw.extend((i, x, y, f, 0))
    validate_widgets(raw)
    parts = theme.split('-')
    if parts[-1].startswith('w'):
        parts.pop()
    flags = parts[1]
    layers = list(theme_layers(theme) or (bytearray(8192), bytearray(8192), bytearray(8192)))
    for side in (1, 2):
        y = g[side * 3 + 1]
        if flags[0] == '1':
            layers[side][128 * y:128 * (y + 1)] = bytes([1]) * 128
        if flags[1] == '1':
            for r in range(y + 1, y + 23):
                layers[side][128 * r] = 1
    if parts[-1].startswith('l'):
        parts.pop()
    if any(any(layer) for layer in layers):
        parts.append('l' + '.'.join(map(encode_layer, layers)))
    parts.append('w' + raw.hex())
    return migrate('-'.join(parts))


def display_name(name):
    if not name:
        return ""
    ascii_name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    ascii_name = "".join(ch for ch in ascii_name if ch.isalnum() or ch in " _-")
    ascii_name = " ".join(ascii_name.split())[:14].strip()
    return ascii_name if any(ch.isalnum() for ch in ascii_name) else ("Theme" if name else "")


def _set_px65(frame, px, py):
    if 0 <= px < 65 and 0 <= py < 8:
        frame[py * 9 + (px >> 3)] |= 0x80 >> (px & 7)


def _draw_rect65(frame, rx, ry, rw, rh, filled):
    if rw <= 0 or rh <= 0:
        return
    for py in range(ry, ry + rh):
        for px in range(rx, rx + rw):
            if filled or py in (ry, ry + rh - 1) or px in (rx, rx + rw - 1):
                _set_px65(frame, px, py)


def render_meter_atlas(meter_style, meter_pair=None):
    """Pre-render levels 1..13 as 13 row-major 65x8 ImageRaw frames (936 B)."""
    out = bytearray(13 * 72)
    raw14 = bytes(meter_pair[0] + meter_pair[1]) if meter_pair else b'\x00' * 14
    for n in range(1, 14):
        frame = bytearray(72)
        if meter_style == 0:
            for i in range(n):
                h = min(i + 1, 7)
                _draw_rect65(frame, i * 5, 8 - h, 4, h, i < 9)
        elif meter_style == 2:
            for count, dx, filled in ((min(n, 9), 0, True), (max(0, n - 9), 45, False)):
                if count > 0:
                    _draw_rect65(frame, dx, 1, count * 5 - 1, 7, filled)
        elif meter_style == 3:
            for i in range(n):
                glyph = raw14[:7] if i < 9 else raw14[7:14]
                for row in range(7):
                    b = glyph[row]
                    for col in range(5):
                        if b & (0x80 >> col):
                            _set_px65(frame, i * 5 + col, 1 + row)
        else:
            for i in range(n):
                _draw_rect65(frame, i * 5, 1, 4, 7, i < 9)
        out[(n - 1) * 72:n * 72] = frame
    return bytes(out)


def render_splash_bitmap(splash_style, custom_logo=None):
    if splash_style == 0:
        return b'\x00' * 32
    if splash_style == 3:
        if not custom_logo or len(custom_logo) != 32 or not any(custom_logo):
            raise ValueError('invalid custom splash bitmap')
        return bytes(custom_logo)
    rows = DIAMOND_LOGO if splash_style == 1 else ANTENNA_LOGO
    return b''.join(row.to_bytes(2, 'big') for row in rows)


def compose_st7565_frame(bg_pixels, cursor_pixels):
    """Composite background + active-VFO layer into 1024 B ST7565 page-major bitmap."""
    out = bytearray(1024)
    for page in range(8):
        y_base = page * 8
        row_base = page * 128
        for x in range(128):
            col_byte = 0
            for bit in range(8):
                idx = (y_base + bit) * 128 + x
                on = 0
                bg = bg_pixels[idx]
                if bg == 1:
                    on = 1
                elif bg == 2:
                    on = 0
                cur = cursor_pixels[idx]
                if cur == 1:
                    on = 1
                elif cur == 2:
                    on = 0
                if on:
                    col_byte |= 1 << bit
            out[row_base + x] = col_byte
    return bytes(out)


def decode_st7565_frame(frame1024):
    """Expand a 1024 B ST7565 page-major bitmap to 8192 row-major 0/1 pixels."""
    if len(frame1024) != 1024:
        raise ValueError('invalid ST7565 frame length')
    pixels = bytearray(8192)
    for page in range(8):
        y_base = page * 8
        row_base = page * 128
        for x in range(128):
            b = frame1024[row_base + x]
            for bit in range(8):
                if b & (1 << bit):
                    pixels[(y_base + bit) * 128 + x] = 1
    return bytes(pixels)


def validate_ext_ops(ext_ops):
    raw = bytes(ext_ops or b'')
    if len(raw) % 6 != 0 or len(raw) // 6 > 16:
        raise ValueError('invalid extended widget op table')
    for i in range(0, len(raw), 6):
        kind, x, y, w, h, _param = raw[i:i + 6]
        if not (1 <= kind <= 4) or w == 0 or h == 0 or x + w > 128 or y + h > 64:
            raise ValueError('invalid extended widget op')
    return raw


def pack_legacy(theme, name=None):
    theme = migrate(theme)
    parts = theme.split('-')
    flags = int(parts[1][0]) | (int(parts[1][1]) << 1)
    layout = theme_layout(theme)
    meter = theme_meter_bitmap(theme)
    battery = theme_battery(theme)
    logo = theme_logo(theme)
    name = display_name(name)
    body = bytearray([flags, *layout, int(battery is not None)])
    body.extend(bytes.fromhex(parts[2]))
    if meter:
        body.extend(bytes(meter[0] + meter[1]))
    if battery:
        body.extend(battery)
    if logo:
        body.extend(logo)
    if name or len(theme_widgets(theme)) == 170:
        encoded_name = name.encode("ascii")
        body.append(len(encoded_name))
        body.extend(encoded_name)
    for pixels in theme_layers(theme) or (bytearray(8192),) * 3:
        token = encode_layer(pixels)
        data = bytes.fromhex(token[1:]) if token != '0' else b''
        body.extend(LAYER.pack({'0': 0, 's': 1, 'p': 2}[token[0]], len(data)))
        body.extend(data)
    widgets = theme_widgets(theme)
    font = next((bytes.fromhex(p[1:]) for p in parts[3:] if p.startswith('f')), None)
    body.append(int(font is not None))
    if font:
        body.extend(font)
    body.extend(widgets)
    version = 9 if len(widgets) == 170 else 8 if name else 7 if logo else 6
    return HEADER.pack(f"K6T{chr(version)}".encode("latin1"), len(body), TARGET, 0, zlib.crc32(body)) + body


def pack(theme, name=None, *, ext_ops=b'', legacy=False):
    if legacy:
        return pack_legacy(theme, name=name)
    theme = migrate(theme)
    parts = theme.split('-')
    flags = int(parts[1][0]) | (int(parts[1][1]) << 1)
    font_sel, inset, meter_style, splash_style = theme_layout(theme)
    meter_pair = theme_meter_bitmap(theme)
    battery = theme_battery(theme)
    logo = theme_logo(theme)
    marker = bytes.fromhex(parts[2])
    widgets = theme_widgets(theme)
    separate_names = int(len(widgets) == 170)
    digit_font = next((bytes.fromhex(p[1:]) for p in parts[3:] if p.startswith('f')), None)
    name = display_name(name)
    encoded_name = name.encode('ascii')
    ext_raw = validate_ext_ops(ext_ops)
    layers = theme_layers(theme) or (bytearray(8192), bytearray(8192), bytearray(8192))

    body = bytearray()
    body.extend([
        flags,
        font_sel,
        inset,
        meter_style,
        splash_style,
        int(battery is not None),
        int(digit_font is not None),
        separate_names,
        len(encoded_name),
        len(ext_raw) // 6,
    ])
    body.extend(encoded_name.ljust(14, b'\x00'))
    body.extend(marker)
    body.extend(render_splash_bitmap(splash_style, logo))
    body.extend(battery if battery is not None else b'\x00' * 120)
    body.extend(render_meter_atlas(meter_style, meter_pair))
    body.extend(digit_font if digit_font is not None else b'\x00' * 132)
    body.extend(compose_st7565_frame(layers[0], layers[1]))
    body.extend(compose_st7565_frame(layers[0], layers[2]))
    body.extend(widgets.ljust(170, b'\x00'))
    assert len(body) == V10_COMPILED_BODY
    body.extend(ext_raw)

    # Compact lossless source trailer (ignored by MCU firmware) so unpack()
    # reconstructs exact 3-layer & custom-meter Designer tokens for editing.
    src = bytearray()
    if meter_style == 3:
        src.extend(bytes(meter_pair[0] + meter_pair[1]))
    for pixels in layers:
        tok = encode_layer(pixels)
        raw_layer = bytes.fromhex(tok[1:]) if tok != '0' else b''
        src.extend(LAYER.pack({'0': 0, 's': 1, 'p': 2}[tok[0]], len(raw_layer)))
        src.extend(raw_layer)
    body.extend(b'TS')
    body.extend(zlib.compress(bytes(src), 9))
    if HEADER.size + len(body) > MAX_BYTES:
        raise ValueError('compiled theme exceeds 8 KiB budget')
    return HEADER.pack(MAGIC_V10, len(body), TARGET, 0, zlib.crc32(body)) + bytes(body)


def _unpack_v10(body, include_name=False):
    if len(body) < V10_COMPILED_BODY:
        raise ValueError('truncated v10 theme payload')
    (
        flags, font, inset, meter, splash,
        has_battery, has_font, separate_names,
        n_name, ext_count,
    ) = body[:10]
    if (
        flags > 3 or font > 1 or inset > 3 or meter > 3 or splash > 3
        or has_battery > 1 or has_font > 1 or separate_names > 1
        or n_name > 14 or ext_count > 16
    ):
        raise ValueError('invalid v10 metadata')
    name_field = body[10:24]
    if any(name_field[n_name:]):
        raise ValueError('non-zero name padding')
    try:
        name = name_field[:n_name].decode('ascii')
    except UnicodeDecodeError as exc:
        raise ValueError('theme display name must be ASCII') from exc
    if any(not (ch.isalnum() or ch in " _-") for ch in name) or (n_name and not name.strip()):
        raise ValueError('invalid theme display name')
    marker = body[24:32]
    if any(b & 1 for b in marker):
        raise ValueError('invalid marker padding')
    splash_bmp = body[32:64]
    if (splash == 0 and any(splash_bmp)) or (splash != 0 and not any(splash_bmp)):
        raise ValueError('invalid splash bitmap')
    if splash in (1, 2) and splash_bmp != render_splash_bitmap(splash):
        raise ValueError('corrupted preset splash bitmap')
    battery_bmp = body[64:184]
    if has_battery == 0:
        if any(battery_bmp):
            raise ValueError('unexpected battery data')
    else:
        for i in range(5):
            chunk = battery_bmp[i * 24:(i + 1) * 24]
            if not any(chunk) or any(b & 127 for b in chunk[2:24:3]):
                raise ValueError('invalid battery sprite')
    meter_atlas = body[184:1120]
    if any(b & 127 for i in range(13 * 8) for b in (meter_atlas[i * 9 + 8],)):
        raise ValueError('invalid meter row padding')
    if not any(meter_atlas):
        raise ValueError('empty meter atlas')
    font_bmp = body[1120:1252]
    if has_font == 0:
        if any(font_bmp):
            raise ValueError('unexpected digit font data')
    else:
        for i in range(11):
            if not any(font_bmp[i * 12:(i + 1) * 12]):
                raise ValueError('empty digit font glyph')
    frame_a = body[1252:2276]
    frame_b = body[2276:3300]
    if flags == 0 and not any(marker) and (not any(frame_a) or not any(frame_b)):
        raise ValueError('missing active VFO indicator')
    w_raw = body[3300:3470]
    if separate_names == 0:
        if any(w_raw[160:]):
            raise ValueError('non-zero trailing widget slots')
        widgets = validate_widgets(w_raw[:160])
    else:
        widgets = validate_widgets(w_raw)
    if any(widgets[i + 3] == 2 for i in range(0, len(widgets), 5)) and not has_font:
        raise ValueError('custom digit font selected without font data')

    ext_end = V10_COMPILED_BODY + ext_count * 6
    if len(body) < ext_end:
        raise ValueError('truncated extended widget ops')
    validate_ext_ops(body[V10_COMPILED_BODY:ext_end])

    trailer = body[ext_end:]
    meter_raw14 = None
    layers_enc = ['0', '0', '0']
    if trailer:
        if len(trailer) < 4 or trailer[:2] != b'TS':
            raise ValueError('invalid source trailer')
        try:
            src = zlib.decompress(trailer[2:], bufsize=8192)
        except zlib.error as exc:
            raise ValueError('corrupted source trailer') from exc
        if len(src) > 8192:
            raise ValueError('oversized source trailer')
        at = 0
        def take_src(n):
            nonlocal at
            if at + n > len(src):
                raise ValueError('truncated source trailer')
            d = src[at:at + n]
            at += n
            return d
        if meter == 3:
            meter_raw14 = take_src(14)
            if any(b & 7 for b in meter_raw14) or not any(meter_raw14[:7]) or not any(meter_raw14[7:]):
                raise ValueError('invalid custom meter source')
        decoded_layers = []
        for idx in range(3):
            kind, n = LAYER.unpack(take_src(LAYER.size))
            if kind > 2 or (kind == 0 and n) or (kind == 1 and not 0 < n <= 2048) or (kind == 2 and n != 2048):
                raise ValueError('invalid layer descriptor in trailer')
            raw = take_src(n)
            part = '0' if kind == 0 else ('s' if kind == 1 else 'p') + raw.hex()
            pix = decode_layer(part)
            decoded_layers.append(pix)
            layers_enc[idx] = encode_layer(pix)
        if at != len(src):
            raise ValueError('unexpected trailing source data')
        pair = (meter_raw14[:7], meter_raw14[7:]) if meter_raw14 else None
        if meter_atlas != render_meter_atlas(meter, pair):
            raise ValueError('compiled meter atlas mismatch')
        if frame_a != compose_st7565_frame(decoded_layers[0], decoded_layers[1]):
            raise ValueError('compiled frame A mismatch')
        if frame_b != compose_st7565_frame(decoded_layers[0], decoded_layers[2]):
            raise ValueError('compiled frame B mismatch')
    elif meter == 3:
        raise ValueError('meter style 3 requires source trailer to unpack token')

    token = f'custom-{flags & 1}{flags >> 1}-{marker.hex()}'
    if any((font, inset, meter, splash)):
        token += f'-{font}{inset}{meter}{splash}'
    if meter == 3 and meter_raw14:
        token += '-m' + meter_raw14.hex()
    if has_battery:
        token += '-b' + battery_bmp.hex()
    if splash == 3:
        token += '-g' + splash_bmp.hex()
    if any(x != '0' for x in layers_enc):
        token += '-l' + '.'.join(layers_enc)
    if has_font:
        token += '-f' + font_bmp.hex()
    token += '-w' + widgets.hex()
    token = validate_theme(token)
    return (token, name) if include_name else token


def unpack(blob, include_name=False):
    if not HEADER.size <= len(blob) <= MAX_BYTES:
        raise ValueError('invalid package size')
    magic, n, target, reserved, crc = HEADER.unpack_from(blob)
    body = blob[HEADER.size:]
    if magic not in ALL_MAGICS or (target, reserved, n, crc) != (TARGET, 0, len(body), zlib.crc32(body)):
        raise ValueError('invalid package header or checksum')
    if magic == MAGIC_V10:
        return _unpack_v10(body, include_name=include_name)
    if len(body) < 14:
        raise ValueError('truncated theme metadata')
    flags, font, inset, meter, splash, battery = body[:6]
    if (
        flags > 3 or battery > 1 or font > 1 or inset > 3 or meter > 3
        or splash > (3 if magic in (b"K6T\x07", b"K6T\x08", b"K6T\x09") else 2)
    ):
        raise ValueError('invalid metadata')
    token = f'custom-{flags & 1}{flags >> 1}-{body[6:14].hex()}'
    at = 14

    def take(k):
        nonlocal at
        if at + k > len(body):
            raise ValueError('truncated package')
        data = body[at:at + k]
        at += k
        return data

    if any((font, inset, meter, splash)):
        token += f'-{font}{inset}{meter}{splash}'
    if meter == 3:
        token += '-m' + take(14).hex()
    if battery:
        token += '-b' + take(120).hex()
    if magic in (b"K6T\x07", b"K6T\x08", b"K6T\x09") and splash == 3:
        token += '-g' + take(32).hex()
    name = ""
    if magic in (b"K6T\x08", b"K6T\x09"):
        n_name = take(1)[0]
        if not (0 if magic == b"K6T\x09" else 1) <= n_name <= 14:
            raise ValueError('invalid theme display name length')
        raw_name = take(n_name)
        try:
            name = raw_name.decode('ascii')
        except UnicodeDecodeError as exc:
            raise ValueError('theme display name must be ASCII') from exc
        if any(not (ch.isalnum() or ch in " _-") for ch in name) or (n_name and not name.strip()):
            raise ValueError('invalid theme display name')
    layers = []
    for _ in range(3):
        kind, k = LAYER.unpack(take(LAYER.size))
        if kind > 2 or (kind == 0 and k) or (kind == 1 and not 0 < k <= 2048) or (kind == 2 and k != 2048):
            raise ValueError('invalid layer descriptor')
        raw = take(k)
        part = '0' if kind == 0 else ('s' if kind == 1 else 'p') + raw.hex()
        layers.append(encode_layer(decode_layer(part)))
    font_data = None
    if magic in (b'K6T\x06', b'K6T\x07', b'K6T\x08', b'K6T\x09'):
        present = take(1)[0]
        if present > 1:
            raise ValueError('invalid font flag')
        if present:
            font_data = take(132)
    widgets = (
        validate_widgets(
            take(
                170 if magic == b"K6T\x09"
                else 160 if magic in (b'K6T\x06', b'K6T\x07', b'K6T\x08')
                else 145 if magic == b'K6T\x05'
                else 75 if magic == b'K6T\x04'
                else 50 if magic == b'K6T\x03'
                else 15
            )
        )
        if magic != MAGIC
        else None
    )
    if at != len(body):
        raise ValueError('unexpected trailing data')
    if any(x != '0' for x in layers):
        token += '-l' + '.'.join(layers)
    if font_data:
        token += "-f" + font_data.hex()
    if widgets:
        token += "-w" + widgets.hex()
    token = validate_theme(token)
    return (token, name) if include_name else token


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    e = sub.add_parser('export')
    e.add_argument('theme')
    e.add_argument('output', type=Path)
    e.add_argument('--name', default='')
    i = sub.add_parser('inspect')
    i.add_argument('input', type=Path)
    args = p.parse_args()
    if args.action == 'export':
        args.output.write_bytes(pack(args.theme, name=args.name))
    else:
        print(unpack(args.input.read_bytes()))


if __name__ == '__main__':
    main()
