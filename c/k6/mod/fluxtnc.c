/* Flux mode-aware KISS TNC loadable module (OFFLINE build, no RF here).
   Raw serial KISS on the programming-cable UART while it runs (API 14):
   KISS type 0x00 port 0 carries AX.25 bytes WITHOUT FCS for the APRS
   backend, exactly what ap_tx_encode expects (17..75 bytes; the host owns
   the callsign bytes, this module never rewrites them). KISS type 0x06 is
   the Flux SET_HARDWARE control plane (see flux_kiss_mux.h and
   docs/k6-flux-kiss-tnc.md). Mode 1 is APRS 1200 DATA; its RX is not advertised
   (no native receive path) and voice Sotto is never advertised as data.
   TX reuses the guarded steps of c/k6/mod/aprsbeacon.c on the CURRENT
   receive frequency: ham TX band check, two-sample RSSI idle check,
   bounded tx_on(3000), afsk_tx_send, tx_off always, no retry. Host KISS
   DATA itself is the explicit TX request (no UI confirmation step), but
   mode selection (SET) never transmits.
   Mode 2, ROBOT-36 (flux_sstv_kiss.h, robot36_tx.h), sends an SSTV picture a row a DATA
   frame, on the air while the rest arrives. It is listed only when scratch has room for
   its rows, and it goes through the same band and carrier checks. While it has nothing to
   send it receives (robot36_gp0.h) in the memory of those rows, and gives the host each
   picture it hears as the same row frames.
   No libraries, no division, no writable statics: state lives in scratch.
   SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 14
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "aprs_tx.h"
#include "flux_kiss_mux.h"
#include "flux_sstv_kiss.h"
#include "robot36_gp0.h"

K6_MODULE_NAME("FLUX TNC");

#ifndef FLUXTNC_RUN_MS
#define FLUXTNC_RUN_MS 3600000u   /* 1 h, like aprskissrx; a key ends it sooner */
#endif
#define FLUXTNC_DRAIN 128u        /* UART bytes per loop turn: bounded, resyncs */
#define FLUXTNC_RX_DRAIN 4u       /* the same while receiving: the capture ring won't wait */
#define FLUXTNC_RX_PACE 72u       /* counts (0.84 ms) for each 8 bytes to the host: 9.5 KB/s */
#define FLUXTNC_RX_AGAIN 2000u    /* ms without the rest of a picture to send: listen again */

/* Everything the module owns lives here, in scratch (never .data/.bss). */
typedef struct {
  fluxk_rx_t kiss;                /* KISS frame reassembly */
  uint8_t pay[FLUXK_MAX_PAYLOAD]; /* one completed frame's payload */
  uint8_t out[96];                /* one encoded response frame */
  uint16_t tx_ok, tx_fail;        /* STATUS counters, saturating */
  uint16_t cur_mode;              /* 0 = none selected */
  uint8_t kiss_on;
  uint8_t keyed;
  uint8_t stop_requested; /* host stop acknowledged before leaving raw UART */
  uint8_t sstv_ok;        /* scratch has room for all of sstv: mode 2 is offered */
  uint8_t sstv_missed, sstv_gap, sstv_cancel, sstv_key;
  uint8_t rx_note, rx_told;  /* a state to report once the row is out; refused a picture */
  uint8_t rx_busy;           /* the host was told of a picture that hasn't ended */
  uint16_t rx_pos;           /* the row frame going out: 0 none, else 1 + its next byte */
  uint16_t rx_pace;
  uint32_t rx_ms, rx_key;
  r36cap_saved_t rf;         /* rf.dma: receiving, with r36cap_t in sstv.slot */
  const k6_api_t *api;
  /* LAST. SET mode 2 starts sstv afresh, so mode 1 may write over it */
  union {
    ap_tx_t enc;          /* mode 1: Bell 202 bitstream being sent */
    fluxs_rx_t sstv;      /* touched only when sstv_ok */
  };
} fluxtnc_t;
#define FLUXTNC_BASE ((unsigned)(__builtin_offsetof(fluxtnc_t, enc) + sizeof(ap_tx_t)))

static void fluxtnc_zero(fluxtnc_t *s) {
  uint8_t *p = (uint8_t *)s;
  unsigned i;
  for (i = 0; i < FLUXTNC_BASE; i++)
    p[i] = 0;
}

/* One response frame: KISS type 0x06 + 'F','X',1,op|0x80,status,body. */
static void fluxtnc_send(const k6_api_t *api, fluxtnc_t *s, unsigned op,
                         unsigned st, const uint8_t *body, unsigned blen) {
  uint8_t d[5 + 2 + 1 + 2 + 1 + 12]; /* hdr + largest LIST entry */
  unsigned dn, n;
  if (api->level < 14 || !api->serial_write)
    return;
  dn = fluxk_resp_hdr(d, op, st);
  {
    unsigned i;
    for (i = 0; i < blen && dn < sizeof d; i++)
      d[dn++] = body[i];
  }
  n = fluxk_kiss_encode(s->out, (unsigned)sizeof s->out, FLUXK_CMD_SETHW,
                        d, dn);
  if (n)
    api->serial_write(s->out, (uint16_t)n);
}

/* Unsolicited command-0 refusal of DATA: standard KISS applications ignore vendor
   command-6 frames, while Flux clients get an explicit no-RF result. */
static void fluxtnc_refuse(fluxtnc_t *s, unsigned st) {
  uint8_t mode[2];
  fluxk_put_u16le(mode, s->cur_mode);
  fluxtnc_send(s->api, s, 0, st, mode, 2);
}

/* ---- mode 2: the picture ---- */
#define R36_CTX fluxtnc_t
/* Rows keep arriving at 115200 through every pixel: one byte a call, straight to its slot.
   Any whole control frame while on the air means stop; it is not answered. */
static void r36_poll(fluxtnc_t *s) {
  unsigned n;
  int c = s->api->serial_read();
  if (c >= 0 && fluxs_feed(&s->sstv, (uint8_t)c, &n) == FLUXS_CTL)
    s->sstv_cancel = 1;
}
static void fluxtnc_sstv_say(fluxtnc_t *s, unsigned state, unsigned next, unsigned missed) {
  uint8_t b[3];
  b[0] = (uint8_t)state;
  b[1] = (uint8_t)next;
  b[2] = (uint8_t)missed;
  fluxtnc_send(s->api, s, FLUXK_OP_SSTV, FLUXK_OK, b, 3);
}
static void fluxtnc_sstv_note(fluxtnc_t *s, unsigned state) {
  fluxtnc_sstv_say(s, state, s->sstv.next, s->sstv_missed);
}
static int r36_stop(fluxtnc_t *s) {
  if (s->api->key_poll() || km_power_switch_off())
    s->sstv_key = 1;
  return s->sstv_key || s->sstv_cancel || s->sstv_gap >= FLUXS_GIVE_UP;
}
static const uint8_t *r36_row(fluxtnc_t *s, unsigned row) {
  const uint8_t *p = fluxs_take(&s->sstv, row);
  if (p)
    s->sstv_gap = 0;
  else {
    s->sstv_gap++;
    s->sstv_missed++;
  }
  fluxtnc_sstv_note(s, FLUXS_SENDING);
  return p;
}
#include "robot36_tx.h"

/* ---- mode 2: receiving ---- */
_Static_assert(sizeof(r36cap_t) <= FLUXS_SLOTS * FLUXS_STRIDE, "the receiver fits the rows");
static r36cap_t *fluxtnc_cap(fluxtnc_t *s) {
  return (r36cap_t *)(void *)s->sstv.slot;
}
static void fluxtnc_rx_start(fluxtnc_t *s) {
  s->rx_note = s->rx_busy = s->rx_told = 0;
  s->rx_pos = s->rx_pace = 0;
  r36cap_start(s->api, fluxtnc_cap(s), &s->rf);
  s->rx_ms = s->api->ms();
}
/* One frame for the host in small pieces, no faster than the UART, so it never blocks. */
static void fluxtnc_rx_push(fluxtnc_t *s, r36cap_t *c) {
  const r36rx_t *r = &c->rx;
  uint8_t out[8];
  unsigned n = 0;
  while (s->rx_pos && n < sizeof out - 1) {
    unsigned at = s->rx_pos++ - 1u, b;
    if (at == 0 || at == 2 + FLUXS_FRAME) {
      out[n++] = FLUXK_FEND;
      if (at)
        s->rx_pos = 0;
      continue;
    }
    b = at == 1 ? FLUXK_CMD_DATA : at == 2 ? r->done : r->row[r->w ^ 1][at - 3];
    if (b == FLUXK_FEND || b == FLUXK_FESC) {
      out[n++] = FLUXK_FESC;
      b = b == FLUXK_FEND ? FLUXK_TFEND : FLUXK_TFESC;
    }
    out[n++] = (uint8_t)b;
  }
  if (n)
    s->api->serial_write(out, (uint16_t)n);
}
static void fluxtnc_rx_turn(fluxtnc_t *s) {
  r36cap_t *c = fluxtnc_cap(s);
  s->rx_pace = (uint16_t)(s->rx_pace + r36cap_drain(c));
  if (c->rx.ev) {
    unsigned ev = c->rx.ev;
    c->rx.ev = 0;
    if (ev & R36RX_START) {
      s->rx_busy = 1;
      fluxtnc_sstv_say(s, FLUXS_HEARING, 0, 0);
    }
    if (ev & R36RX_ROW)
      s->rx_pos = 1;               /* the one before went out in at most 0.1 of its 0.15 s */
    if (ev & R36RX_END)
      s->rx_note = c->rx.good == FLUXS_ROWS ? FLUXS_HEARD : FLUXS_LOST;
  }
  if (s->rx_pace >= FLUXTNC_RX_PACE) {
    s->rx_pace = 0;
    if (s->rx_pos)
      fluxtnc_rx_push(s, c);
    else if (s->rx_note) {
      fluxtnc_sstv_say(s, s->rx_note, c->rx.good, c->rx.missed);
      s->rx_note = s->rx_busy = s->rx_told = 0;
    }
  }
}
/* The host is about to send a row, whose place in memory the receiver has. 0: a picture is
   coming in, the row is dropped and its sender told, once. */
static int fluxtnc_rx_yield(fluxtnc_t *s) {
  if (!s->rx_busy) {
    r36cap_halt(&s->rf);
    return 1;
  }
  s->sstv.bad = 1;
  if (!s->rx_told) {
    s->rx_told = 1;
    fluxtnc_refuse(s, FLUXK_ERR_BUSY);
  }
  return 0;
}

/* The API26 callback is NEW and is not wire-compatible with all older
   experimental API26+ images. Generic Data-pack bundles compile it OUT.
   Enable only for a TNC built and distributed together with a verified
   K6_MODE_REGISTRY firmware image. Exact level==26 avoids accidental
   invocation of unrelated extension slots in existing API29 radios. */
#if defined(FLUXTNC_ENABLE_HOST_MODE_REGISTRY) && FLUXTNC_ENABLE_HOST_MODE_REGISTRY == 1
#define FLUXTNC_CAN_DISCOVER(api) (((api)->level == 26 || (api)->level == 27) && (api)->mode_info != 0)
#else
#define FLUXTNC_CAN_DISCOVER(api) 0
#endif

/* Host-owned mailbox staging (c/k6/mod/k6_packet_mailbox.h). Compiled OUT
   unless FLUXTNC_ENABLE_PACKET_MAILBOX=1 AND the host is exactly API 27
   with mb_version == K6MB_VERSION (1) and a non-NULL stage_packet: never
   an arbitrary API29 tail slot on an old physical build. Staging only
   COPIES bytes to host storage; the TNC keys nothing on this path. */
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
#include "k6_packet_mailbox.h"
#define FLUXTNC_CAN_MAILBOX(api) \
  ((api)->level == 27 && (api)->mb_version == (uint32_t)K6MB_VERSION && \
   (api)->stage_packet != 0)
#else
#define FLUXTNC_CAN_MAILBOX(api) 0
#endif

/* API26 optional installed-provider registry. The firmware scans metadata
   without launching a second module or touching the TNC code arena.
   Only known Sotto *voice-only* entries may be selected. 1 found, 0
   absent, -1 malformed or SPI busy. */
static int fluxtnc_provider_find(const k6_api_t *api, uint16_t wanted,
                                 k6_mode_info_t *out) {
  unsigned i;
  if (!FLUXTNC_CAN_DISCOVER(api))
    return 0;
  for (i = 0; i < 32; i++) {
    int r = api->mode_info((uint32_t)i, out);
    if (r < 0)
      return -1;
    if (r == 0)
      return 0;
    if (!fluxk_provider_valid(out->mode_id, out->flags, out->max_payload,
                              out->name_len, out->name))
      return -1;
    if (out->mode_id == wanted)
      return 1;
  }
  return -1; /* unbounded or corrupted enumerator: fail closed */
}

/* SET_HARDWARE request dispatch. */
static void fluxtnc_sethw(const k6_api_t *api, fluxtnc_t *s,
                          const uint8_t *p, unsigned n, int afsk_ok) {
  unsigned op = 0, alen = 0, st;
  uint8_t body[2 + 2 + 1 + 12];
  unsigned blen = 0;
  if (n >= 4 && p[0] == (uint8_t)'F' && p[1] == (uint8_t)'X')
    op = (unsigned)p[3] & 0x7Fu;   /* best-effort echo for the reply */
  st = fluxk_fx_parse(p, n, &op, &alen);
  if (!st)
    st = fluxk_sethw_validate(op, alen);
  if (!st) {
    const uint8_t *args = p + 4;
    if (op == FLUXK_OP_LIST) {
      /* One frame per advertised mode, then the 0xFFFF terminator. */
      unsigned i;
      uint8_t e[2 + 1 + 2 + 1 + 12];
      if (afsk_ok) {
        for (i = 0; i < fluxk_n_backends(); i++) {
          const fluxk_backend_t *b = &fluxk_backends[i];
          unsigned el = fluxk_list_body(e, b->mode_id, b->flags,
                                        b->max_payload, b->name, b->name_len);
          fluxtnc_send(api, s, op, FLUXK_OK, e, el);
        }
      }
      if (s->sstv_ok)
        fluxtnc_send(api, s, op, FLUXK_OK, e,
                     fluxk_list_body(e, FLUXK_MODE_ROBOT36,
                                     FLUXK_FLAG_TX | FLUXK_FLAG_RX, FLUXS_FRAME, "ROBOT-36", 8));
      if (FLUXTNC_CAN_DISCOVER(api)) {
        k6_mode_info_t info;
        unsigned seen = 0;
        for (i = 0; i < 32; i++) {
          int r = api->mode_info((uint32_t)i, &info);
          unsigned bit;
          if (r < 0) {
            fluxtnc_send(api, s, op, FLUXK_ERR_BUSY, 0, 0);
            return;
          }
          if (r == 0)
            break;
          if (!fluxk_provider_valid(info.mode_id, info.flags,
                                    info.max_payload, info.name_len, info.name)) {
            fluxtnc_send(api, s, op, FLUXK_ERR_UNSUPPORTED, 0, 0);
            return;
          }
          bit = (info.mode_id == 0x0100u) ? 1u : 2u;
          if (seen & bit)
            continue; /* duplicate installed providers: one mode per identity */
          seen |= bit;
          blen = fluxk_list_body(e, info.mode_id, info.flags,
                                 info.max_payload, info.name, info.name_len);
          fluxtnc_send(api, s, op, FLUXK_OK, e, blen);
        }
      }
      blen = fluxk_list_body(e, 0xFFFFu, 0, 0, 0, 0);
      fluxtnc_send(api, s, op, FLUXK_OK, e, blen);
      return;
    }
    if (op == FLUXK_OP_STOP) {
      s->stop_requested = 1; /* no RF, orderly exit in main loop */
    } else if (op == FLUXK_OP_GET) {
      blen = fluxk_put_u16le(body, s->cur_mode);
    } else if (op == FLUXK_OP_SET) {
      uint16_t id =
          (uint16_t)((unsigned)args[0] | ((unsigned)args[1] << 8));
      const fluxk_backend_t *b = fluxk_backend_find(id);
      if (id == FLUXK_MODE_ROBOT36 && s->sstv_ok) {
        fluxs_reset(&s->sstv);
        s->cur_mode = id;
        if (!s->rf.dma)
          fluxtnc_rx_start(s);     /* CAPS says whether it runs */
        blen = fluxk_put_u16le(body, id);
      } else if (b) {
        if (!afsk_ok)
          st = FLUXK_ERR_UNSUPPORTED;
        else {
          s->cur_mode = id;          /* selection only: never transmits */
          blen = fluxk_put_u16le(body, id);
        }
      } else {
        k6_mode_info_t info;
        int found = fluxtnc_provider_find(api, id, &info);
        if (found < 0)
          st = FLUXK_ERR_BUSY;
        else if (!found) {
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
          if (FLUXTNC_CAN_MAILBOX(api) && id != 0 && id != 0xFFFFu) {
            /* Provider-selected, pending host verification: selection
               alone never transmits. DATA below stages the frame into
               the host mailbox (no keying here); the provider claim
               enforces identity/capability and refuses voice-only or
               unknown providers without RF. */
            s->cur_mode = id;
            blen = fluxk_put_u16le(body, id);
          } else
            st = FLUXK_ERR_UNKNOWN;
#else
          st = FLUXK_ERR_UNKNOWN;
#endif
        } else {
          s->cur_mode = id;          /* voice-only; DATA below must refuse */
          blen = fluxk_put_u16le(body, id);
        }
      }
      if (s->cur_mode != FLUXK_MODE_ROBOT36)
        r36cap_stop(api, &s->rf);
    } else if (op == FLUXK_OP_CAPS) {
      blen = fluxk_put_u16le(body, s->rf.dma ? FLUXS_FRAME : 0); /* max_rx */
      blen += fluxk_put_u16le(body + blen,
                             s->cur_mode == FLUXK_MODE_ROBOT36 ? FLUXS_FRAME :
                             (afsk_ok && s->cur_mode == FLUXK_MODE_APRS1200) ?
                               FLUXK_MAX_PAYLOAD : 0);
    } else {                       /* STATUS */
      blen = fluxk_put_u16le(body, s->tx_ok);
      blen += fluxk_put_u16le(body + blen, s->tx_fail);
    }
  }
  fluxtnc_send(api, s, op, st, body, blen);
}

/* TX goes on the current frequency: a ham TX band, and two separated samples not above the
   observed B-chip idle floor, as in aprsbeacon.c. This coarse carrier check is NOT a full
   CSMA scheme. */
static int fluxtnc_channel_ok(const k6_api_t *api) {
  if (!fluxk_hz_ok(api->rx_hz()))
    return 0;
  api->delay_us(200000);
  if (KM_RSSI_DBM(api->fd_read(0x67)) > FLUXK_BUSY_DBM)
    return 0;
  api->delay_us(100000);
  return KM_RSSI_DBM(api->fd_read(0x67)) <= FLUXK_BUSY_DBM;
}

/* The first rows are in: the rest arrive while these go out. */
static void fluxtnc_picture(const k6_api_t *api, fluxtnc_t *s) {
  int r;
  s->sstv_missed = s->sstv_gap = s->sstv_cancel = 0;
  r36cap_stop(api, &s->rf);
  r = fluxtnc_channel_ok(api) ? r36_send(api, s) : -7;
  fluxk_sat_inc(r ? &s->tx_fail : &s->tx_ok);
  if (r == -7 || r == -3)          /* never keyed */
    fluxtnc_refuse(s, r == -7 ? FLUXK_ERR_BUSY : FLUXK_ERR_REFUSED);
  else
    fluxtnc_sstv_note(s, r ? FLUXS_STOPPED : FLUXS_SENT);
  fluxs_reset(&s->sstv);
  if (!s->sstv_key)
    fluxtnc_rx_start(s);
}

/* DATA dispatch: encode + guarded TX chain, or drop without keying.
   Returns 1 when exactly one packet was staged into the host mailbox: the
   caller must then release the UART/foreground and return K6MB_TNC_STAGED
   so the host can dispatch a provider after this module returns (never
   nested). Returns 0 otherwise (sent natively, refused, or dropped). */
static int fluxtnc_data(const k6_api_t *api, fluxtnc_t *s,
                        const uint8_t *p, unsigned n, int afsk_ok) {
  if (!fluxk_data_tx_ok(s->cur_mode, n, afsk_ok)) {
    unsigned st = n > FLUXK_MAX_PAYLOAD ? FLUXK_ERR_TOO_LONG :
                  n < FLUXK_MIN_APRS ? FLUXK_ERR_MALFORMED :
                  FLUXK_ERR_UNSUPPORTED;
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
    /* Non-native selected mode with an exact level-27 mailbox host: stage
       for the host dispatcher instead of keying here. Known voice-only
       entries (Sotto) stay refused; the provider claim re-verifies
       capability, so a voice-only or unknown id can never reach RF. */
    if (st == FLUXK_ERR_UNSUPPORTED && FLUXTNC_CAN_MAILBOX(api)) {
      k6_mode_info_t voice;
      int known_voice = fluxtnc_provider_find(api, s->cur_mode, &voice);
      if (known_voice <= 0 && n <= K6MB_MAX_PAYLOAD) {
        if (api->stage_packet(s->cur_mode, p, (uint16_t)n) == 0)
          return 1;
        st = FLUXK_ERR_BUSY;   /* host could not take it: fail closed */
      }
    }
#endif
    fluxk_sat_inc(&s->tx_fail);
    fluxtnc_refuse(s, st);
    return 0;
  }
  if (!ap_tx_encode(&s->enc, p, n) || s->enc.bits > 1024) {
    fluxk_sat_inc(&s->tx_fail);
    return 0;
  }
  if (!fluxtnc_channel_ok(api)) {
    fluxk_sat_inc(&s->tx_fail);
    return 0;
  }
  if (api->tx_on(3000) != 0) {
    fluxk_sat_inc(&s->tx_fail);
    return 0;
  }
  s->keyed = 1;
  if (api->afsk_tx_send(s->enc.data, s->enc.bits))
    fluxk_sat_inc(&s->tx_fail);
  else
    fluxk_sat_inc(&s->tx_ok);
  api->tx_off();
  s->keyed = 0;
  return 0;
}

int k6_main(const k6_api_t *api) {
  uint32_t room, t0;
  unsigned i;
  int r = 0, stopped = 0;
  fluxtnc_t *s;
  int afsk_ok;
  if (api->level < 14 || !api->kiss_mode || !api->serial_read ||
      !api->serial_write)
    return -3;
  s = (fluxtnc_t *)api->scratch(&room);
  if (!s || room < FLUXTNC_BASE)
    return -8;
  fluxtnc_zero(s);
  s->api = api;
  s->sstv_ok = room >= (uint32_t)sizeof *s;
  /* afsk_tx_send is level 13: present when level >= 14, but check the
     pointer anyway so a non-B image degrades to control-plane only. */
  afsk_ok = api->level >= 13 && api->afsk_tx_send != 0;
  if (api->kiss_mode(1) != 0) {
    api->say("flux tnc: KISS mode refused");
    return -4;
  }
  s->kiss_on = 1;
  api->say("flux tnc: KISS TNC up");
  t0 = api->ms();
  for (;;) {
    if (s->rf.dma) {
      /* everything else waits for its turn: the ring holds 0.37 ms */
      fluxtnc_rx_turn(s);
      if (api->ms() - s->rx_key < 50u)
        goto serial;
      s->rx_key = api->ms();
    } else if (s->rf.rf && api->ms() - s->rx_ms > FLUXTNC_RX_AGAIN) {
      r36cap_stop(api, &s->rf);
      fluxs_reset(&s->sstv);
      fluxtnc_rx_start(s);
    }
    if (km_power_switch_off()) {
      r = -2;
      break;
    }
    if (api->level >= 4 ? api->key_poll() : api->key_down()) {
      r = -2;
      stopped = 1;
      break;
    }
    if (api->ms() - t0 >= FLUXTNC_RUN_MS)
      break;
  serial:
    for (i = 0; i < (s->rf.dma ? FLUXTNC_RX_DRAIN : FLUXTNC_DRAIN); i++) {
      int c;
      if (s->rf.dma && s->rx_pos)
        break;                     /* a reply would land inside the row going out */
      c = api->serial_read();
      if (c < 0)
        break;
      {
        unsigned type = 0, n = 0;
        int fr;
        if (s->cur_mode == FLUXK_MODE_ROBOT36) {
          s->rx_ms = api->ms();
          if (s->rf.dma && fluxs_at_row(&s->sstv) && !fluxtnc_rx_yield(s))
            continue;
          fr = fluxs_feed(&s->sstv, (uint8_t)(c & 255), &n);
          if (fr == FLUXS_ROW && fluxs_ready(&s->sstv)) {
            fluxtnc_picture(api, s);
            if (s->sstv_key)
              break;
          } else if (fr == FLUXS_CTL && s->sstv.type == FLUXK_CMD_SETHW) {
            fluxtnc_sethw(api, s, s->sstv.ctl, n, afsk_ok);
            if (s->stop_requested)
              break;
          }
          continue;
        }
        fr = fluxk_rx_feed(&s->kiss, (uint8_t)(c & 255), &type,
                              s->pay, &n);
        if (fr == FLUXK_KISS_FRAME) {
          unsigned port = (type >> 4) & 15u, cmd = type & 15u;
          if (port == 0 && cmd == FLUXK_CMD_DATA) {
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
            /* Staged: release the UART/foreground now. The host runs the
               provider entry action after k6_main returns (never nested),
               then resumes the TNC session and reports completion. s is
               scratch/arena memory the host must NOT touch after return:
               the staged bytes already live in host storage. */
            if (fluxtnc_data(api, s, s->pay, n, afsk_ok)) {
              r = K6MB_TNC_STAGED;
              stopped = 1;   /* staged: outer loop must exit, no "down" */
              break;         /* out of the drain loop; checked below */
            }
#else
            fluxtnc_data(api, s, s->pay, n, afsk_ok);
#endif
          } else if (port == 0 && cmd == FLUXK_CMD_SETHW) {
            fluxtnc_sethw(api, s, s->pay, n, afsk_ok);
            if (s->stop_requested)
              break; /* never consume a queued DATA frame after STOP */
          }
          /* Other ports/commands: ignored, never key. */
        }
      }
    }
    if (s->sstv_key) {
      r = -2;
      stopped = 1;
      break;
    }
    if (s->stop_requested) {
      /* Let the bounded KISS UART ACK drain before restoring CPS mode. */
      api->delay_us(50000);
      break;
    }
    if (!s->rf.dma)
      api->delay_us(5000);
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
    if (r == K6MB_TNC_STAGED)
      break;                       /* staged: release foreground now */
  }
#else
  }
#endif
  r36cap_stop(api, &s->rf);
  if (s->keyed)                    /* never leave the TX keyed */
    api->tx_off();
  if (s->kiss_on) {
    api->kiss_mode(0);
    s->kiss_on = 0;
  }
#if defined(FLUXTNC_ENABLE_PACKET_MAILBOX) && FLUXTNC_ENABLE_PACKET_MAILBOX == 1
  if (r == K6MB_TNC_STAGED)
    api->say("flux tnc: packet staged");
  else if (!stopped)
    api->say("flux tnc: down");
#else
  if (!stopped)
    api->say("flux tnc: down");
#endif
  return r;
}
