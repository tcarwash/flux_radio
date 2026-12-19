/* K6T v10 compiled data-only validation for a read-only SPI-backed theme.
 * Portable C variant of firmware/k6-aura/theme-reader.rs open(). The caller
 * owns the KUL2 range; no global mutable state or direct SPI access here.
 * Invalid/unavailable data returns 0 without exposing partial metadata.
 * SPDX-License-Identifier: MIT */
#include <stdint.h>
#include <stddef.h>

#define K6THEME_MAX_BYTES   8192u
#define K6THEME_HEADER      12u
#define K6THEME_NAME_OFF    22u
#define K6THEME_MARKER_OFF  36u
#define K6THEME_SPLASH_OFF  44u
#define K6THEME_BATTERY_OFF 76u
#define K6THEME_METER_OFF   196u
#define K6THEME_FONT_OFF    1132u
#define K6THEME_FRAME_A_OFF 1264u
#define K6THEME_FRAME_B_OFF 2288u
#define K6THEME_FLAT_OFF    3312u
#define K6THEME_EXT_OFF     3482u

typedef int (*k6theme_read_t)(void *, uint16_t, uint8_t *, uint16_t);

typedef struct {
    uint8_t kind;
    uint16_t offset, len;
} k6theme_layer_t;

typedef struct {
    uint8_t flags,font,inset,meter,splash;
    uint16_t logo_offset,name_offset;
    uint8_t name_len,marker[8];
    uint16_t meter_offset,battery_offset;
    k6theme_layer_t layers[3];
    uint16_t flat_offset;
    uint8_t separate_names;
    uint16_t font_offset;
    uint8_t has_battery,has_font,ext_ops;
} k6theme_result_t;

extern uint32_t k6_crc32(uint32_t crc, const uint8_t *buf, size_t n);

static uint16_t le16(const uint8_t *p) {
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1]<<8));
}
static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1]<<8) |
           ((uint32_t)p[2]<<16) | ((uint32_t)p[3]<<24);
}
static int has_ink(k6theme_read_t read, void *ctx, uint16_t at,
                   uint16_t len, uint8_t buf[48]) {
    uint32_t stop = (uint32_t)at + (uint32_t)len;
    int ink = 0;
    if (stop > 65535u) return -1;
    while ((uint32_t)at < stop) {
        unsigned n = (unsigned)(stop - at);
        unsigned i;
        if (n > 48u) n = 48u;
        if (!read(ctx, at, buf, (uint16_t)n)) return -1;
        for (i = 0; i < n; i++) {
            if (buf[i] != 0) ink = 1;
        }
        at = (uint16_t)(at + n);
    }
    return ink;
}
static int check_envelope(k6theme_read_t read, void *ctx,
                          uint8_t *ver, uint16_t *end_out) {
    uint8_t header[12], buf[48];
    uint16_t at, end;
    uint32_t declared, expected, crc = 0;
    if (!read(ctx, 0, header, 12u) ||
        header[0] != 'K' || header[1] != '6' || header[2] != 'T' ||
        header[3] < 6 || header[3] > 10 ||
        header[6] != 1 || header[7] != 0) {
        return 0;
    }
    declared = (uint32_t)K6THEME_HEADER + (uint32_t)le16(header + 4);
    if (declared > K6THEME_MAX_BYTES || declared < 35u) return 0;
    end = (uint16_t)declared;
    expected = le32(header + 8);
    at = K6THEME_HEADER;
    while (at < end) {
        unsigned n = (unsigned)(end - at);
        if (n > 48u) n = 48u;
        if (!read(ctx, at, buf, (uint16_t)n)) return 0;
        crc = k6_crc32(crc, buf, n);
        at = (uint16_t)(at + n);
    }
    if (crc != expected) return 0;
    *ver = header[3];
    *end_out = end;
    return 1;
}
static int widget_size(uint8_t source, uint8_t font, uint16_t *w, uint16_t *h) {
    *h = 8;
    if (font) {
        if (source != 8 && source != 13) return 0;
        if (font == 1) { *w = 54; *h = 10; return 1; }
        if (font == 2) { *w = 72; *h = 12; return 1; }
        return 0;
    }
    switch (source) {
      case 0: case 7: case 12: *w = 30; return 1;
      case 1: case 6: case 11: case 29: case 30: case 31: *w = 10; return 1;
      case 2: *w = 17; return 1;
      case 3: *w = 60; return 1;
      case 4: *w = 65; return 1;
      case 5: case 10: *w = 7; return 1;
      case 8: case 13: *w = 82; *h = 17; return 1;
      case 9: case 14: *w = 12; *h = 6; return 1;
      case 15: case 22: case 18: case 25: *w = 16; *h = 6; return 1;
      case 16: case 23: *w = 24; *h = 6; return 1;
      case 17: case 24: case 19: case 26: *w = 4; *h = 6; return 1;
      case 20: case 27: *w = 20; *h = 6; return 1;
      case 21: case 28: *w = 32; *h = 6; return 1;
      case 32: case 33: *w = 60; return 1;
      default: return 0;
    }
}

/* The public result is valid only on 1; callers must not inspect it on 0.
 * Read callbacks are bounded by the caller's validated KUL2 object length.
 * Legacy offset and layers[] fields are preserved for existing read-only
 * module callers; K6T v10 has no RLE/2bpp layers. */
int k6theme_open(k6theme_read_t read, void *ctx, k6theme_result_t *out) {
    uint8_t buf[48];
    uint8_t ver = 0, flags, font, inset, meter, splash;
    uint8_t has_battery, has_font, separate_names, name_len, ext_ops;
    uint16_t end = 0;
    unsigned i, j, count, nonblank = 0, has_marker = 0;
    int ink;
    uint32_t seen[2] = {0, 0};
    k6theme_result_t t = {0};

    if (!read || !out) return 0;
    if (!check_envelope(read, ctx, &ver, &end)) return 0;
    if (ver != 10 || end < K6THEME_EXT_OFF) return 0;
    if (!read(ctx, K6THEME_HEADER, buf, 32u)) return 0;

    flags = buf[0];
    font = buf[1];
    inset = buf[2];
    meter = buf[3];
    splash = buf[4];
    has_battery = buf[5];
    has_font = buf[6];
    separate_names = buf[7];
    name_len = buf[8];
    ext_ops = buf[9];

    if (flags > 3 || font > 1 || inset > 3 || meter > 3 || splash > 3 ||
        has_battery > 1 || has_font > 1 || separate_names > 1 ||
        name_len > 14 || ext_ops > 16 ||
        (uint32_t)K6THEME_EXT_OFF + (uint32_t)ext_ops * 6u > (uint32_t)end) {
        return 0;
    }
    for (i = name_len; i < 14u; i++) {
        if (buf[10u + i] != 0) return 0;
    }
    for (i = 0; i < name_len; i++) {
        uint8_t b = buf[10u + i];
        if ((b >= '0' && b <= '9') || (b >= 'A' && b <= 'Z') ||
            (b >= 'a' && b <= 'z')) {
            nonblank = 1;
        } else if (b != ' ' && b != '_' && b != '-') {
            return 0;
        }
    }
    if (name_len != 0 && !nonblank) return 0;

    for (i = 0; i < 8u; i++) {
        uint8_t b = buf[24u + i];
        if (b & 1u) return 0;
        if (b) has_marker = 1;
        t.marker[i] = b;
    }

    ink = has_ink(read, ctx, K6THEME_SPLASH_OFF, 32u, buf);
    if (ink < 0 || ((splash != 0) != (ink != 0))) return 0;

    if (has_battery == 0) {
        ink = has_ink(read, ctx, K6THEME_BATTERY_OFF, 120u, buf);
        if (ink != 0) return 0;
    } else {
        for (i = 0; i < 5u; i++) {
            ink = 0;
            if (!read(ctx, (uint16_t)(K6THEME_BATTERY_OFF + i * 24u), buf, 24u)) {
                return 0;
            }
            for (j = 0; j < 24u; j++) {
                if (buf[j] != 0) ink = 1;
            }
            if (!ink) return 0;
            for (j = 2u; j < 24u; j += 3u) {
                if (buf[j] & 127u) return 0;
            }
        }
    }

    ink = 0;
    for (i = 0; i < 26u; i++) {
        unsigned col = 0;
        if (!read(ctx, (uint16_t)(K6THEME_METER_OFF + i * 36u), buf, 36u)) {
            return 0;
        }
        for (j = 0; j < 36u; j++) {
            if (col == 8u) {
                if (buf[j] & 127u) return 0;
                col = 0;
            } else {
                col++;
            }
            if (buf[j] != 0) ink = 1;
        }
    }
    if (!ink) return 0;

    if (has_font == 0) {
        ink = has_ink(read, ctx, K6THEME_FONT_OFF, 132u, buf);
        if (ink != 0) return 0;
    } else {
        for (i = 0; i < 11u; i++) {
            ink = has_ink(read, ctx, (uint16_t)(K6THEME_FONT_OFF + i * 12u), 12u, buf);
            if (ink != 1) return 0;
        }
    }

    if (flags == 0 && !has_marker) {
        ink = has_ink(read, ctx, K6THEME_FRAME_A_OFF, 1024u, buf);
        if (ink != 1) return 0;
        ink = has_ink(read, ctx, K6THEME_FRAME_B_OFF, 1024u, buf);
        if (ink != 1) return 0;
    }

    count = separate_names ? 34u : 32u;
    for (i = 0; i < 34u; i++) {
        uint16_t width, height;
        uint8_t source;
        unsigned bank;
        uint32_t bit;
        if (!read(ctx, (uint16_t)(K6THEME_FLAT_OFF + i * 5u), buf, 5u)) return 0;
        if (i >= count) {
            for (j = 0; j < 5u; j++) {
                if (buf[j] != 0) return 0;
            }
            continue;
        }
        source = buf[0];
        if (!widget_size(source, buf[3], &width, &height)) return 0;
        if ((buf[3] == 2 && has_font == 0) || source >= count || buf[4] > 1) {
            return 0;
        }
        bank = source >> 5;
        bit = (uint32_t)1u << (source & 31u);
        if ((seen[bank] & bit) != 0 ||
            (unsigned)buf[1] + (unsigned)width > 128u ||
            (unsigned)buf[2] + (unsigned)height > 64u) {
            return 0;
        }
        seen[bank] |= bit;
    }

    for (i = 0; i < ext_ops; i++) {
        if (!read(ctx, (uint16_t)(K6THEME_EXT_OFF + i * 6u), buf, 6u)) return 0;
        if (buf[0] < 1 || buf[0] > 4 || buf[3] == 0 || buf[4] == 0 ||
            (unsigned)buf[1] + (unsigned)buf[3] > 128u ||
            (unsigned)buf[2] + (unsigned)buf[4] > 64u) {
            return 0;
        }
    }

    t.flags = flags;
    t.font = font;
    t.inset = inset;
    t.meter = meter;
    t.splash = splash;
    t.has_battery = has_battery;
    t.has_font = has_font;
    t.separate_names = separate_names;
    t.name_len = name_len;
    t.ext_ops = ext_ops;
    t.logo_offset = splash ? K6THEME_SPLASH_OFF : 0u;
    t.name_offset = name_len ? K6THEME_NAME_OFF : 0u;
    t.meter_offset = K6THEME_METER_OFF;
    t.battery_offset = has_battery ? K6THEME_BATTERY_OFF : 0u;
    t.flat_offset = K6THEME_FLAT_OFF;
    t.font_offset = has_font ? K6THEME_FONT_OFF : 0u;
    *out = t;
    return 1;
}
