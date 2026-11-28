/* Explicit opt-in, size-bounded, transport-agnostic Flux inbox object codec.
 *
 * Payload only: the caller must choose an available KUL2 logical object ID,
 * obtain user permission, and use the EXISTING transactional user-store API.
 * No hard-coded sector/slot, flash erase/program, persistent globals, heap,
 * radio, serial, PTT, privileged event or module launch. SPDX-License-Identifier: MIT.
 */
#ifndef K6_INBOX_SNAPSHOT_H
#define K6_INBOX_SNAPSHOT_H
#include "k6_shared_notifications.h"
#define K6NS_FN static __attribute__((unused))
#define K6NS_VERSION 1u
#define K6NS_HEADER 12u
#define K6NS_ENTRY 40u
#define K6NS_MAX_ENTRIES 3u /* keep 1 slot for trusted system messages */
#define K6NS_MAX_LEN (K6NS_HEADER+K6NS_MAX_ENTRIES*K6NS_ENTRY+4u)
#define K6NS_OK 0
#define K6NS_E_INPUT (-1)
#define K6NS_E_CONSENT (-2)
#define K6NS_E_TRUNCATED (-3)
#define K6NS_E_CORRUPT (-4)
#define K6NS_E_BUSY (-5)

K6NS_FN uint32_t k6ns_crc_update(uint32_t crc,uint8_t v) {
  unsigned k;
  crc ^= v;
  for(k=0;k<8;k++) crc=(crc>>1)^((crc&1u)?0xEDB88320u:0u);
  return crc;
}
K6NS_FN uint32_t k6ns_crc(const uint8_t *src,unsigned length) {
  unsigned i;
  uint32_t crc=0xffffffffu;
  for(i=0;i<length;i++) crc=k6ns_crc_update(crc,src[i]);
  return crc^0xffffffffu;
}
K6NS_FN void k6ns_put_u32(uint8_t *buf,uint32_t value) {
  unsigned i;
  for(i=0;i<4;i++) buf[i]=(uint8_t)(value>>(i*8));
}
K6NS_FN uint32_t k6ns_get_u32(const uint8_t *buf) {
  return (uint32_t)buf[0]|((uint32_t)buf[1]<<8)|
         ((uint32_t)buf[2]<<16)|((uint32_t)buf[3]<<24);
}
K6NS_FN int k6ns_valid_text(const uint8_t *src,unsigned length) {
  unsigned i;
  if(!src || !length || length>K6SN_TEXT_MAX) return 0;
  for(i=0;i<length;i++) if(src[i]<32 || src[i]>126) return 0;
  return 1;
}
K6NS_FN int k6ns_valid_call(const uint8_t *p) {
  unsigned i,any=0;
  for(i=0;i<8;i++) if(p[i]) any=1;
  return !any || k6sn_call_valid(p);
}
/* Serialize ONLY user-visible inbox messages; never system/error events or
 * modem status notices. The output is unencrypted plaintext and must never
 * be stored without explicit user consent. Entries restore without a TTL:
 * choosing persistence means retention until explicit user deletion.
 * Refuse rather than silently truncate a queue with >3 inbox entries. */
K6NS_FN int k6ns_pack(const k6sn_box_t *b,uint8_t *out,unsigned capacity,
                      unsigned user_opt_in,unsigned *len_out) {
  unsigned i,j,count=0,pos=K6NS_HEADER;
  if(!b || !out || !len_out) return K6NS_E_INPUT;
  if(user_opt_in!=1) return K6NS_E_CONSENT;
  if(b->count>K6SN_DEPTH) return K6NS_E_INPUT;
  for(i=0;i<b->count;i++) {
    const k6sn_notice_t *n=&b->queue[i];
    if(n->kind!=K6SN_INBOX) continue;
    if(++count>K6NS_MAX_ENTRIES || !n->source || !n->nonce ||
       n->unread>1 || !k6ns_valid_call(n->callsign) ||
       !k6ns_valid_text(n->text,n->length)) return K6NS_E_INPUT;
  }
  if(capacity<K6NS_HEADER+count*K6NS_ENTRY+4u) return K6NS_E_TRUNCATED;
  out[0]='F';out[1]='I';out[2]='N';out[3]='1';
  out[4]=K6NS_VERSION;out[5]=(uint8_t)count;out[6]=0;out[7]=0;
  k6ns_put_u32(out+8,b->generation);
  for(i=0;i<b->count;i++) {
    const k6sn_notice_t *n=&b->queue[i];
    if(n->kind!=K6SN_INBOX) continue;
    out[pos]=(uint8_t)n->source;
    out[pos+1]=(uint8_t)(n->source>>8);
    k6ns_put_u32(out+pos+2,n->nonce);
    out[pos+6]=n->unread;
    out[pos+7]=n->length;
    for(j=0;j<8;j++) out[pos+8+j]=n->callsign[j];
    for(j=0;j<K6SN_TEXT_MAX;j++) out[pos+16+j]=j<n->length?n->text[j]:0;
    pos+=K6NS_ENTRY;
  }
  k6ns_put_u32(out+pos,k6ns_crc(out,pos));
  *len_out=pos+4;
  return K6NS_OK;
}
/* Validate without allocating or mutating a notification shelf. */
K6NS_FN int k6ns_validate(const uint8_t *src,unsigned length) {
  unsigned i,j,n;
  if(!src) return K6NS_E_INPUT;
  if(length<K6NS_HEADER+4) return K6NS_E_TRUNCATED;
  if(src[0]!='F'||src[1]!='I'||src[2]!='N'||src[3]!='1'||
     src[4]!=K6NS_VERSION || src[5]>K6NS_MAX_ENTRIES ||
     src[6]!=0 || src[7]!=0) return K6NS_E_CORRUPT;
  n=src[5];
  if(length!=K6NS_HEADER+n*K6NS_ENTRY+4u) return K6NS_E_TRUNCATED;
  if(k6ns_get_u32(src+length-4)!=k6ns_crc(src,length-4)) return K6NS_E_CORRUPT;
  /* Validate every entry and cross-entry source/nonce duplication before
   * clearing/rewriting b. In-place b remains unchanged for bad snapshots. */
  for(i=0;i<n;i++) {
    const uint8_t *p=src+K6NS_HEADER+i*K6NS_ENTRY;
    uint16_t source=(uint16_t)p[0]|((uint16_t)p[1]<<8);
    unsigned own_unread=0;
    if(!source || !k6ns_get_u32(p+2) || p[6]>1 ||
       !k6ns_valid_call(p+8) || !k6ns_valid_text(p+16,p[7])) return K6NS_E_CORRUPT;
    for(j=p[7];j<K6SN_TEXT_MAX;j++) if(p[16+j]!=0) return K6NS_E_CORRUPT;
    for(j=0;j<i;j++) {
      const uint8_t *previous=src+K6NS_HEADER+j*K6NS_ENTRY;
      uint16_t prev_source=(uint16_t)previous[0]|((uint16_t)previous[1]<<8);
      if(source==prev_source && k6ns_get_u32(p+2)==k6ns_get_u32(previous+2))
        return K6NS_E_CORRUPT;
      if(source==prev_source && previous[6]) own_unread++;
    }
    if(p[6] && own_unread>=2) return K6NS_E_CORRUPT;
  }
  return K6NS_OK;
}
/* Validate the ENTIRE object before changing a caller's RAM shelf. Restore
 * is permitted only into an empty shelf at startup and with explicit opt-in;
 * otherwise transient system notifications could be erased. On success the
 * recovered entries are normal INBOX/OPEN items, never SYSTEM/RECHECK,
 * executable commands, modem TX or automatically displayed action requests.
 * This serializer is not a cryptographic signature: it detects random NOR
 * corruption but does not authenticate an attacker-modified SPI object. */
K6NS_FN int k6ns_restore(k6sn_box_t *b,const uint8_t *src,unsigned length,
                         unsigned user_opt_in,uint32_t now_ms) {
  unsigned i,j,n,pos=K6NS_HEADER;
  int valid;
  uint32_t saved_generation;
  if(!b || !src) return K6NS_E_INPUT;
  if(user_opt_in!=1) return K6NS_E_CONSENT;
  if(b->count || b->unread) return K6NS_E_BUSY;
  valid=k6ns_validate(src,length);
  if(valid!=K6NS_OK) return valid;
  n=src[5];
  saved_generation=k6ns_get_u32(src+8);
  k6sn_init(b);
  b->generation=saved_generation;
  for(i=0;i<n;i++) {
    const uint8_t *p=src+pos;
    const uint8_t *call=p+8;
    unsigned nonzero=0;
    uint32_t seq=0;
    int rc;
    for(j=0;j<8;j++) if(call[j]) nonzero=1;
    rc=k6sn_publish(b,now_ms,(uint16_t)p[0]|((uint16_t)p[1]<<8),
                    K6SN_INBOX,K6SN_ACT_OPEN,0,
                    nonzero?call:0,p+16,p[7],k6ns_get_u32(p+2),0,&seq);
    /* All input/preflight conditions were checked above, so this cannot
     * fail unless the data structure contract changes. */
    if(rc!=K6SN_OK) return K6NS_E_CORRUPT;
    if(!p[6]) {
      b->queue[b->count-1].unread=0;
      b->unread--;
    }
    pos+=K6NS_ENTRY;
  }
  return K6NS_OK;
}
#endif
