/* FLUX TNC mode 2, ROBOT-36: a picture over KISS, sent while it arrives. Pure C, no k6_api.
   A picture is 115,200 bytes, ten times the module arena, so the radio keeps a window of
   rows and the host sends the next ones as rows go out (3.2 KB/s of the UART's 11.5).

   Host -> radio: KISS DATA (type 0x00, port 0), one row each, exactly 481 bytes:
     row (0-239), 320 Y, 160 chroma (R-Y on even rows, B-Y on odd; 0-255, 128 = no color)
   Radio -> host: Flux command 7 replies (type 0x06, 'F' 'X' 1 0x87 status), body
     state u8 (1 sending, 2 sent, 3 stopped), next u8, missed u8
   The host may send rows below next + FLUXS_AHEAD, and starts with next = 0. The radio
   keys up once rows 0..FLUXS_AHEAD-1 are in. A row that is late or damaged goes out gray
   and counts as missed; FLUXS_GIVE_UP of them in a row end the transmission.
   SPDX-License-Identifier: MIT */
#ifndef FLUX_SSTV_KISS_H
#define FLUX_SSTV_KISS_H
#include "flux_kiss_mux.h"

#define FLUXK_MODE_ROBOT36 2u
#define FLUXK_OP_SSTV 7u           /* replies only */
#define FLUXS_ROWS 240u
#define FLUXS_STRIDE 480u
#define FLUXS_FRAME (1u + FLUXS_STRIDE)
#define FLUXS_SLOTS 8u             /* a power of two */
#define FLUXS_AHEAD (FLUXS_SLOTS - 1u) /* the row on the air keeps its slot */
#define FLUXS_GIVE_UP 4u
#define FLUXS_NONE 0xFFu
enum { FLUXS_SENDING = 1, FLUXS_SENT = 2, FLUXS_STOPPED = 3 };

typedef struct {
  uint16_t pos;                    /* bytes of this frame so far, type byte included */
  uint8_t in, esc, bad;
  uint8_t type, row;
  uint8_t next;                    /* the first row not yet on the air */
  uint8_t have[FLUXS_SLOTS];       /* the row whole in each slot, or FLUXS_NONE */
  uint8_t ctl[FLUXK_PARSE_BUF];    /* any other frame's payload */
  uint8_t slot[FLUXS_SLOTS][FLUXS_STRIDE];
} fluxs_rx_t;

FLUXK_FN void fluxs_reset(fluxs_rx_t *r) {
  unsigned i;
  r->pos = 0;
  r->in = 1;                       /* a shared FEND may already have opened the frame */
  r->esc = r->bad = 0;
  r->next = 0;
  for (i = 0; i < FLUXS_SLOTS; i++)
    r->have[i] = FLUXS_NONE;
}
/* the rows the radio needs before it keys up are all in */
FLUXK_FN int fluxs_ready(const fluxs_rx_t *r) {
  unsigned i;
  for (i = 0; i < FLUXS_AHEAD; i++)
    if (r->have[i] != i)
      return 0;
  return 1;
}
enum { FLUXS_NEED = 0, FLUXS_CTL = 1, FLUXS_ROW = 2 };
/* One UART byte. FLUXS_CTL: r->type and ctl[0..*n) are a frame that isn't a row. A row goes
   straight to its slot, which counts only once the frame ends at the right length. */
FLUXK_FN int fluxs_feed(fluxs_rx_t *r, uint8_t b, unsigned *n) {
  if (b == FLUXK_FEND) {
    unsigned pos = r->pos;
    int ok = r->in && !r->bad && !r->esc && pos > 1;
    r->in = 1;
    r->pos = 0;
    r->esc = r->bad = 0;
    if (!ok)
      return FLUXS_NEED;
    if (r->type == FLUXK_CMD_DATA) {
      if (pos != 1 + FLUXS_FRAME)
        return FLUXS_NEED;
      r->have[r->row & (FLUXS_SLOTS - 1u)] = r->row;
      return FLUXS_ROW;
    }
    *n = pos - 1;
    return FLUXS_CTL;
  }
  if (!r->in || r->bad)
    return FLUXS_NEED;
  if (r->esc) {
    r->esc = 0;
    if (b == FLUXK_TFEND)
      b = FLUXK_FEND;
    else if (b == FLUXK_TFESC)
      b = FLUXK_FESC;
    else {
      r->bad = 1;
      return FLUXS_NEED;
    }
  } else if (b == FLUXK_FESC) {
    r->esc = 1;
    return FLUXS_NEED;
  }
  if (r->pos == 0)
    r->type = b;
  else if (r->type != FLUXK_CMD_DATA) {
    if (r->pos > sizeof r->ctl)
      r->bad = 1;
    else
      r->ctl[r->pos - 1] = b;
  } else if (r->pos == 1) {
    /* outside the window it would land on a row still waiting or on the air */
    if (b >= FLUXS_ROWS || b < r->next || (unsigned)(b - r->next) >= FLUXS_AHEAD)
      r->bad = 1;
    else {
      r->row = b;
      r->have[b & (FLUXS_SLOTS - 1u)] = FLUXS_NONE;
    }
  } else if (r->pos > FLUXS_FRAME)
    r->bad = 1;
  else
    r->slot[r->row & (FLUXS_SLOTS - 1u)][r->pos - 2] = b;
  if (!r->bad)
    r->pos++;
  return FLUXS_NEED;
}
/* the row about to go on the air, or 0 if it isn't here; opens the window by one */
FLUXK_FN const uint8_t *fluxs_take(fluxs_rx_t *r, unsigned row) {
  unsigned k = row & (FLUXS_SLOTS - 1u);
  r->next = (uint8_t)(row + 1);
  return r->have[k] == row ? r->slot[k] : 0;
}
#endif
