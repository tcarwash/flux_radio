/* SSTV ID: sends a callsign card (color bars, the callsign, FLUX SSTV) as a Robot 36 picture,
   with no computer. The callsign is the radio's APRS callsign setting; without one it refuses.
   M sends once on the frequency the radio is on (37 s), any key stops it. The card is drawn a
   line at a time inside each sync pulse, so no picture is stored. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 15
#define K6_MODULE_OPT z
#include "k6ui.h"
K6_MODULE_NAME("SSTV ID");

typedef struct {
  const k6_api_t *api;
  unsigned ncall;
  char call[8];
  uint8_t line[480];
  uint8_t settings[KM_SETTINGS_BYTES];
  ui_t ui;
} sstvid_t;
#define R36_CTX sstvid_t
static const uint8_t *r36_row(sstvid_t *s, unsigned row);
static void r36_poll(sstvid_t *s) { (void)s; }
static int r36_stop(sstvid_t *s) { return s->api->key_poll() || km_power_switch_off(); }
#include "robot36_tx.h"

/* 5x7, five columns a glyph, bit 0 at the top: 0-9, A-Z, '-', '/' */
static const uint8_t font[38][5] = {
  {0x3E,0x51,0x49,0x45,0x3E},{0x00,0x42,0x7F,0x40,0x00},{0x42,0x61,0x51,0x49,0x46},
  {0x21,0x41,0x45,0x4B,0x31},{0x18,0x14,0x12,0x7F,0x10},{0x27,0x45,0x45,0x45,0x39},
  {0x3C,0x4A,0x49,0x49,0x30},{0x01,0x71,0x09,0x05,0x03},{0x36,0x49,0x49,0x49,0x36},
  {0x06,0x49,0x49,0x29,0x1E},{0x7E,0x11,0x11,0x11,0x7E},{0x7F,0x49,0x49,0x49,0x36},
  {0x3E,0x41,0x41,0x41,0x22},{0x7F,0x41,0x41,0x22,0x1C},{0x7F,0x49,0x49,0x49,0x41},
  {0x7F,0x09,0x09,0x09,0x01},{0x3E,0x41,0x49,0x49,0x7A},{0x7F,0x08,0x08,0x08,0x7F},
  {0x00,0x41,0x7F,0x41,0x00},{0x20,0x40,0x41,0x3F,0x01},{0x7F,0x08,0x14,0x22,0x41},
  {0x7F,0x40,0x40,0x40,0x40},{0x7F,0x02,0x0C,0x02,0x7F},{0x7F,0x04,0x08,0x10,0x7F},
  {0x3E,0x41,0x41,0x41,0x3E},{0x7F,0x09,0x09,0x09,0x06},{0x3E,0x41,0x51,0x21,0x5E},
  {0x7F,0x09,0x19,0x29,0x46},{0x46,0x49,0x49,0x49,0x31},{0x01,0x01,0x7F,0x01,0x01},
  {0x3F,0x40,0x40,0x40,0x3F},{0x1F,0x20,0x40,0x20,0x1F},{0x3F,0x40,0x38,0x40,0x3F},
  {0x63,0x14,0x08,0x14,0x63},{0x07,0x08,0x70,0x08,0x07},{0x61,0x51,0x49,0x45,0x43},
  {0x08,0x08,0x08,0x08,0x08},{0x20,0x10,0x08,0x04,0x02}};

static int glyph(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'Z') return c - 'A' + 10;
  return c == '-' ? 36 : c == '/' ? 37 : -1;
}

/* x0..x1 (even) of the line in one color; c is the chroma this row carries */
static void fill(sstvid_t *s, unsigned x0, unsigned x1, uint8_t y, uint8_t c) {
  for (; x0 < x1; x0++) {
    s->line[x0] = y;
    s->line[R36_W + (x0 >> 1)] = c;
  }
}

/* white text centered on the line, dots sx wide (even) and sy tall, its top row at `top` */
static void text(sstvid_t *s, unsigned row, unsigned top, unsigned sx, unsigned sy,
                 const char *t, unsigned n) {
  unsigned bit = 0, x = ((R36_W - n * 6 * sx + sx) >> 1) & ~1u, i;
  if (row < top) return;
  for (row -= top; row >= sy; row -= sy) bit++;
  if (bit > 6) return;
  for (; n; n--, t++, x += sx) {
    int g = glyph(*t);
    for (i = 0; i < 5; i++, x += sx)
      if (g >= 0 && ((font[g][i] >> bit) & 1)) fill(s, x, x + sx, 255, 128);
  }
}

static const uint8_t *r36_row(sstvid_t *s, unsigned row) {
  /* Y, R-Y, B-Y: white, yellow, cyan, green, magenta, red, blue, black */
  static const uint8_t bars[8][3] = {{255,128,128},{226,149,1},{179,1,171},{150,21,44},
                                     {105,235,212},{76,255,85},{29,107,255},{0,128,128}};
  unsigned odd = row & 1, i, sx;
  if (row < 80) {
    for (i = 0; i < 8; i++) fill(s, 40 * i, 40 * i + 40, bars[i][0], bars[i][1 + odd]);
  } else if (row < 176) {
    fill(s, 0, R36_W, 15, odd ? 192 : 118);   /* dark blue */
    for (sx = 8; s->ncall * 6 * sx > 312; sx -= 2) {}
    text(s, row, 94, sx, 10, s->call, s->ncall);
  } else {
    fill(s, 0, R36_W, 0, 128);
    text(s, row, 192, 4, 4, "FLUX SSTV", 9);
  }
  return s->line;
}

int k6_main(const k6_api_t *api) {
  uint32_t room, hz, t0;
  sstvid_t *s;
  char l[32];
  int i, key, r;
  if (api->level < 15) return -3;
  s = (sstvid_t *)api->scratch(&room);
  if (room < sizeof *s) return -8;
  s->api = api;
  ui_begin(&s->ui, api, "SSTV ID", "ROBOT 36 COLOR");
  if (!s->ui.on) return -7;
  if (api->settings_read(s->settings, sizeof s->settings) != (int)sizeof s->settings) return -4;
  for (i = 0; i < 7; i++) {
    char c = (char)s->settings[KM_SETTINGS_APRS_CALLSIGN + i];
    if (glyph(c) < 0) break;
    s->call[i] = c;
  }
  s->call[i] = 0;
  s->ncall = (unsigned)i;
  hz = api->rx_hz();
  if (i < 3) {
    ui_text(&s->ui, 2, "NO CALLSIGN");
    ui_text(&s->ui, 3, "SET IT IN APRS");
    ui_end(&s->ui, 0, 0);
    return -6;
  }
  ui_text(&s->ui, 2, s->call);
  ui_mhz(l, hz);
  ui_text(&s->ui, 3, l);
  if (!((hz >= 144000000u && hz <= 148000000u) || (hz >= 420000000u && hz <= 450000000u))) {
    ui_end(&s->ui, "NOT A TX BAND", 0);
    return -2;
  }
  ui_text(&s->ui, 4, "SENDS FOR 37 S");
  ui_text(&s->ui, 5, "M:send  EXIT:cancel");
  ui_now(&s->ui);
  ui_release(&s->ui);              /* the menu key that launched this doesn't send */
  t0 = api->ms();
  do {
    key = ui_key(&s->ui);
    if (key == 'X' || api->ms() - t0 > 60000) return -4;
    api->delay_us(10000);
  } while (key != 'M');
  ui_text(&s->ui, 5, "ANY KEY: STOP");
  ui_text(&s->ui, 1, "SENDING");
  ui_now(&s->ui);
  ui_release(&s->ui);
  /* two samples of the channel, as aprsbeacon.c: a coarse carrier check */
  r = 0;
  for (i = 0; i < 2 && !r; i++) {
    api->delay_us(100000);
    if (KM_RSSI_DBM(api->fd_read(0x67)) > -82) r = -7;
  }
  if (!r) r = r36_send(api, s);
  api->say(r ? "sstvid: not sent" : "sstvid: sent");
  ui_tx_end(&s->ui, r, hz, "SENT");
  return r;
}
