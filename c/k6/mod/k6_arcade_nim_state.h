/* Pure, allocation-free Radio Arcade Nim state machine for Cortex-M0.
 *
 * Mirrors tools/k6_radio_arcade.py: session-directed 35-byte turn messages,
 * deterministic CRC32 state tags, duplicate suppression, ACKs and bounds.
 * State tags and frame CRCs detect disagreement/corruption, NOT forged peers.
 * No radio, PTT, SPI, UART, device registers or module API calls.
 * SPDX-License-Identifier: MIT */
#ifndef K6_ARCADE_NIM_STATE_H
#define K6_ARCADE_NIM_STATE_H
#include "k6_arcade_wire.h"

#define K6_AN_STONES 12u
#define K6_AN_MAX_TAKE 3u
#define K6_AN_FN static inline

typedef struct {
  uint32_t session;
  uint16_t turn;
  uint8_t stones;
  uint8_t local_who; /* 1=starter, 2=other station */
  uint8_t next_who;  /* 0 after winner, else 1 or 2 */
  uint8_t winner;    /* 0 if undecided, else 1 or 2 */
  uint8_t pending;
  uint8_t has_last;
  uint8_t local[8], remote[8], starter[8], other[8];
  uint8_t pending_wire[K6_ARC_FRAME_LEN];
  uint8_t last_wire[K6_ARC_FRAME_LEN];
  uint8_t last_reply[K6_ARC_FRAME_LEN];
} k6_an_t;

K6_AN_FN int k6_an_equal(const uint8_t *a, const uint8_t *b, unsigned n) {
  unsigned i;
  for (i=0;i<n;i++) if (a[i]!=b[i]) return 0;
  return 1;
}
K6_AN_FN void k6_an_copy(uint8_t *dst, const uint8_t *src, unsigned n) {
  unsigned i;
  for (i=0;i<n;i++) dst[i]=src[i];
}

/* Incremental reflected IEEE CRC32, seeded and finalized as zlib.crc32. */
K6_AN_FN uint32_t k6_an_crc_byte(uint32_t crc, uint8_t b) {
  unsigned j;
  crc ^= b;
  for (j=0;j<8;j++) crc=(crc>>1)^((crc&1u)?0xEDB88320u:0u);
  return crc;
}

/* Exactly Python NimPeer._tag():
 * b'FluxArcade/Nim1' + <IHH session,turn,stones> + 8-byte
 * starter + 8-byte other + 8-byte next-player OR winner callsign.
 */
K6_AN_FN uint32_t k6_an_tag(const k6_an_t *s) {
  static const uint8_t prefix[]="FluxArcade/Nim1";
  uint32_t c=0xFFFFFFFFu;
  unsigned i;
  const uint8_t *current;
  if (!s || !(s->next_who || s->winner)) return 0;
  for (i=0;i<sizeof(prefix)-1;i++) c=k6_an_crc_byte(c,prefix[i]);
  for (i=0;i<4;i++) c=k6_an_crc_byte(c,(uint8_t)(s->session>>(8*i)));
  for (i=0;i<2;i++) c=k6_an_crc_byte(c,(uint8_t)(s->turn>>(8*i)));
  c=k6_an_crc_byte(c,s->stones);
  c=k6_an_crc_byte(c,0); /* stones is H, high byte zero */
  for (i=0;i<8;i++) c=k6_an_crc_byte(c,s->starter[i]);
  for (i=0;i<8;i++) c=k6_an_crc_byte(c,s->other[i]);
  current=(s->next_who?s->next_who:s->winner)==1?s->starter:s->other;
  for (i=0;i<8;i++) c=k6_an_crc_byte(c,current[i]);
  return c^0xFFFFFFFFu;
}

/* Callsigns arrive canonical (NUL-padded ASCII), session nonzero. */
K6_AN_FN int k6_an_init(k6_an_t *s, const uint8_t local[8],
                        const uint8_t remote[8], const uint8_t starter[8],
                        uint32_t session) {
  unsigned i;
  if (!s || !local || !remote || !starter || !session ||
      !k6_arc_call_valid(local) || !k6_arc_call_valid(remote) ||
      !k6_arc_call_valid(starter) || k6_an_equal(local,remote,8) ||
      (!k6_an_equal(starter,local,8) && !k6_an_equal(starter,remote,8)))
    return -1;
  for (i=0;i<sizeof(*s);i++) ((uint8_t *)s)[i]=0;
  s->session=session;
  s->stones=K6_AN_STONES;
  s->local_who=k6_an_equal(starter,local,8)?1:2;
  s->next_who=1;
  k6_an_copy(s->local,local,8);
  k6_an_copy(s->remote,remote,8);
  k6_an_copy(s->starter,starter,8);
  k6_an_copy(s->other,s->local_who==1?remote:local,8);
  return 0;
}

K6_AN_FN int k6_an_apply(k6_an_t *s, unsigned who, unsigned take) {
  if (!s || s->winner || s->turn==0xFFFFu || !who ||
      s->next_who!=who || take<1 || take>K6_AN_MAX_TAKE || take>s->stones)
    return -1;
  s->turn++;
  s->stones=(uint8_t)(s->stones-take);
  if (!s->stones) {s->winner=(uint8_t)who;s->next_who=0;}
  else s->next_who=(uint8_t)(3u-who);
  return 0;
}

/* On success return 0 and write 35 bytes to out. Outgoing turns are sent
 * ONLY by a separate, explicitly authorized packet-modem workflow. */
K6_AN_FN int k6_an_move(k6_an_t *s, unsigned take,
                        uint8_t out[K6_ARC_FRAME_LEN]) {
  k6_arc_frame_t f;
  if (!s || !out || s->pending || s->winner || s->next_who!=s->local_who ||
      s->turn==0xFFFFu || take<1 || take>K6_AN_MAX_TAKE || take>s->stones)
    return -1;
  f.kind=K6_ARC_MOVE;
  f.session=s->session;
  f.turn=(uint16_t)(s->turn+1);
  k6_an_copy(f.sender,s->local,8);
  k6_an_copy(f.receiver,s->remote,8);
  f.state_tag=k6_an_tag(s);
  f.action=(uint8_t)take;
  if (k6_arc_encode(out,&f) || k6_an_apply(s,s->local_who,take)) return -1;
  s->pending=1;
  k6_an_copy(s->pending_wire,out,K6_ARC_FRAME_LEN);
  return 0;
}

/* Receive a *demodulated* canonical packet of exactly 35 bytes.
 *  1: valid MOVE accepted or identical replay; reply ACK written to out.
 *  0: ACK accepted, or duplicate/no-pending ACK ignored; no reply.
 * -1: bad/foreign/stale/conflicting frame, state unchanged; no reply.
 * No RF callback is invoked, and no response is sent automatically.
 */
K6_AN_FN int k6_an_receive(k6_an_t *s, const uint8_t *in, unsigned n,
                           uint8_t out[K6_ARC_FRAME_LEN]) {
  k6_arc_frame_t f, prior, ack;
  if (!s || !in || !out || k6_arc_decode(&f,in,n)) return -1;
  if (f.session!=s->session || !k6_an_equal(f.sender,s->remote,8) ||
      !k6_an_equal(f.receiver,s->local,8)) return -1;
  if (f.kind==K6_ARC_ACK) {
    if (!s->pending) return 0;
    if (k6_arc_decode(&prior,s->pending_wire,K6_ARC_FRAME_LEN) ||
        f.turn!=prior.turn || f.action!=prior.action ||
        f.state_tag!=k6_an_tag(s)) return -1;
    s->pending=0;
    return 0;
  }
  if (s->has_last && k6_an_equal(s->last_wire,in,K6_ARC_FRAME_LEN)) {
    k6_an_copy(out,s->last_reply,K6_ARC_FRAME_LEN);
    return 1;
  }
  if (s->turn==0xFFFFu || f.turn!=s->turn+1 ||
      f.state_tag!=k6_an_tag(s) || s->next_who==(uint8_t)0 ||
      s->next_who==(uint8_t)s->local_who || s->winner) return -1;
  if (k6_an_apply(s,(unsigned)(3u-s->local_who),f.action)) return -1;
  ack.kind=K6_ARC_ACK;
  ack.session=s->session;
  ack.turn=s->turn;
  k6_an_copy(ack.sender,s->local,8);
  k6_an_copy(ack.receiver,s->remote,8);
  ack.state_tag=k6_an_tag(s);
  ack.action=f.action;
  /* Cache the accepted wire BEFORE writing the ACK: a compact caller may
   * reuse one 35-byte packet buffer for RX and reply TX. */
  k6_an_copy(s->last_wire,in,K6_ARC_FRAME_LEN);
  if (k6_arc_encode(out,&ack)) return -1;
  /* A valid subsequent opponent MOVE implicitly proves delivery of our own
   * pending MOVE, even if the reply ACK was lost. */
  s->pending=0;
  s->has_last=1;
  k6_an_copy(s->last_reply,out,K6_ARC_FRAME_LEN);
  return 1;
}
#endif
