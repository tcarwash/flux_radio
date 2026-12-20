/* UV-21 color presentation of Flux's horizontal SURF geometry.
 * Frequency runs left-to-right over 63 two-pixel bins (128x160 portrait
 * glass); signal strength grows UP and history grows DOWN. This is only
 * rendering: core sweep, peak, scan, key, RF and audio behavior is unchanged.
 * Included into the pinned upstream SURF in an isolated build overlay.
 * SPDX-License-Identifier: MIT */
#define HOR_X 1
#define HOR_BW 2
#define HOR_BAR_TOP 42
#define HOR_BAR_BASE 90
#define HOR_AXIS_Y 91
#define HOR_LABEL_Y 98
#define HOR_HISTORY_Y 106
#define HOR_HISTORY_H (MSG_Y - HOR_HISTORY_Y - 2)

static void axis(sf_t *s) {
  const uv_api_t *api = s->api;
  char label[12];
  int i, sign;
  if (!s->sdirty && s->scen == s->cen && s->ssi == s->si) return;
  s->scen = s->cen;
  s->ssi = s->si;
  /* Keep bars and frequency labels in separate horizontal bands. */
  api->fill(0, HOR_AXIS_Y, SCR_W, HOR_HISTORY_Y - HOR_AXIS_Y, BG);
  api->fill(HOR_X, HOR_AXIS_Y, HOR_BW * NV, 1, DIM);
  for (i = 0; i < (int)(sizeof TICKS / sizeof TICKS[0]); i++) {
    uint32_t off = 1000u * TICKS[i];
    int major = TICKS[i] == 20 || TICKS[i] == 100 ||
                TICKS[i] == 1000 || TICKS[i] == 10000;
    if (off > U_HZ * SPANS[s->si]) break;
    for (sign = -1; sign <= 1; sign += 2) {
      uint32_t freq = sign < 0 ? s->cen - off : s->cen + off;
      int j = bin_of(s, freq);
      if (j >= 0) api->fill(HOR_X + HOR_BW * j, HOR_AXIS_Y + 1,
                            1, major ? 5 : 2, DIM);
    }
  }
  api->fill(HOR_X + HOR_BW * C, HOR_AXIS_Y - 1, 2, 8, MID);
  /* The physical 128px width leaves room for +/-20k as well as both
   * edge frequencies without obscuring the waterfall or top readout. */
  uint32_t span = U_HZ * SPANS[s->si];
  if (s->cen >= span) {
    edge_mhz(label, s->cen - span, span);
    api->text(0, HOR_LABEL_Y, label, DIM, BG, 0);
  }
  edge_mhz(label, s->cen + span, span);
  api->text(98, HOR_LABEL_Y, label, DIM, BG, 0);
  api->text(36, HOR_LABEL_Y, "-20K", DIM, BG, 0);
  api->text(78, HOR_LABEL_Y, "+20K", DIM, BG, 0);
}

static void rows_draw(sf_t *s, const uint8_t *top) {
  const uv_api_t *api = s->api;
  unsigned i;
  if (s->sdirty)
    api->fill(HOR_X, HOR_BAR_TOP, HOR_BW * NV,
              HOR_BAR_BASE - HOR_BAR_TOP, BG);
  for (i = 0; i < NV; i++) {
    int x = HOR_X + HOR_BW * i;
    int len = bin_hz(s, i) ? bar_len(s, i) : 0;
#if UV21_HIST
    int col = heat_q(s, i);
    if (col == HUNK) len = 0;
    uint16_t ink = surf_heat(col & 15);
#else
    int col = !bin_hz(s, i) ? 0 : i == C ? (s->audio ? 3 : 2) : 1;
    uint16_t ink = col == 3 ? LIVE : col == 2 ? MID : BAR;
#endif
    int mark = 0;
    if (top[i]) {
      mark = 1 + (int)((uint32_t)top[i] * (BW - CW - 2) / HMAX);
      if (mark < len + 2) mark = len + 2;
      if (mark > BW - CW) mark = BW - CW;
    }
#if UV21_HIST
    uint16_t row = (uint16_t)((unsigned)len | (unsigned)mark << 6 |
                              (unsigned)col << 12);
#else
    uint16_t row = (uint16_t)((unsigned)len | (unsigned)mark << 7 |
                              (unsigned)col << 14);
#endif
    if (!s->sdirty && s->srow[i] == row) continue;
    if (!s->sdirty)
      api->fill(x, HOR_BAR_TOP, HOR_BW, HOR_BAR_BASE - HOR_BAR_TOP, BG);
    if (len)
      api->fill(x, HOR_BAR_BASE - len, HOR_BW, len, ink);
    if (mark)
      api->fill(x, HOR_BAR_BASE - mark - CW, HOR_BW, CW, FG);
    s->srow[i] = row;
  }
}

#if UV21_HIST
static void hist_draw(sf_t *s) {
  const uv_api_t *api = s->api;
  uint8_t bins[NV];
  uint16_t px[HOR_BW];
  int c, k, i;
  hist_sync(s);
  if (s->hcen != s->cen) s->hcen = s->cen, s->hdirty = 1;
  if (!s->hdirty && !s->sdirty) return;
  s->hdirty = 0;
  for (c = 0; c < HN && c < HOR_HISTORY_H; c++) {
    k = s->hhead - c;
    if (k < 0) k += HN;
    hist_col(s, k, bins);
    /* Newest sweep at top, oldest at bottom; two physical X pixels
     * per frequency bin. Existing historical center remapping is kept. */
    api->px_begin(HOR_X, HOR_HISTORY_Y + c, HOR_BW * NV, 1);
    for (i = 0; i < NV; i++) {
      px[0] = surf_heat(bins[i]);
      px[1] = px[0];
      api->px_put(px, HOR_BW);
    }
    api->px_end();
  }
}
#endif
