/* FN1 experimental public presence/selective-call metadata, transport-neutral. MIT */
#ifndef FLUX_NETWORK_H
#define FLUX_NETWORK_H
#include "flux_wire.h"
#include "flux_station_presence.h"
#define FLUX_NET_BYTES 32u
#define FLUX_NET_PEERS 8u
#define FLUX_NET_CAP_PRESENCE 1u
#define FLUX_NET_CAP_CALL 2u
#define FLUX_NET_CAP_MESSAGE 4u /* advertised ability, no message protocol yet */
#define FLUX_NET_CAP_MASK 7u
enum {FLUX_NET_HELLO=1,FLUX_NET_CALL=2};
enum {FLUX_NET_INVALID=-1,FLUX_NET_DUPLICATE=0,FLUX_NET_HEARD=1,FLUX_NET_ADDRESSED=2};
typedef struct {uint32_t session;uint16_t seq,caps;uint8_t kind,from[8],to[8];} flux_net_frame_t;
static inline int flux_net_equal(const uint8_t*a,const uint8_t*b){
    for(unsigned i=0;i<8;i++)if(a[i]!=b[i])return 0;
    return 1;
}
static inline int flux_net_valid(const flux_net_frame_t*f){
    static const uint8_t empty[8]={0};
    if(!f||!f->session||!f->seq||!flux_presence_call_valid(f->from)||
       !(f->caps&FLUX_NET_CAP_PRESENCE)||(f->caps&~FLUX_NET_CAP_MASK))return 0;
    if(f->kind==FLUX_NET_HELLO)return flux_net_equal(f->to,empty);
    return f->kind==FLUX_NET_CALL&&(f->caps&FLUX_NET_CAP_CALL)&&flux_presence_call_valid(f->to)&&!flux_net_equal(f->from,f->to);
}
static inline int flux_net_encode(uint8_t*b,unsigned n,const flux_net_frame_t*f){
    if(!b||n!=FLUX_NET_BYTES||!flux_net_valid(f))return 0;
    b[0]='F';b[1]='N';b[2]=1;b[3]=f->kind;
    flux_put16(b+4,f->caps);flux_put16(b+6,f->seq);flux_put32(b+8,f->session);
    for(unsigned i=0;i<8;i++){b[12+i]=f->from[i];b[20+i]=f->to[i];}
    b[28]=b[29]=0;flux_put16(b+30,flux_crc16(b,30));return 1;
}
static inline int flux_net_decode(flux_net_frame_t*f,const uint8_t*b,unsigned n){
    if(!f||!b||n!=FLUX_NET_BYTES||b[0]!='F'||b[1]!='N'||b[2]!=1||b[28]||b[29]||flux_get16(b+30)!=flux_crc16(b,30))return 0;
    flux_net_frame_t t;
    t.kind=b[3];t.caps=(uint16_t)flux_get16(b+4);t.seq=(uint16_t)flux_get16(b+6);t.session=flux_get32(b+8);
    for(unsigned i=0;i<8;i++){t.from[i]=b[12+i];t.to[i]=b[20+i];}
    if(!flux_net_valid(&t))return 0;
    f->kind=t.kind;f->caps=t.caps;f->seq=t.seq;f->session=t.session;
    for(unsigned i=0;i<8;i++){f->from[i]=t.from[i];f->to[i]=t.to[i];}
    return 1;
}
typedef struct {uint32_t session,heard_ms,hz;uint16_t seq,caps;uint8_t call[8];} flux_net_peer_t;
typedef struct {flux_net_peer_t peer[FLUX_NET_PEERS];} flux_net_state_t;
static inline void flux_net_init(flux_net_state_t*s){if(s)for(unsigned i=0;i<FLUX_NET_PEERS;i++)s->peer[i].session=0;}
/* Call periodically (and on input). Use monotonic wrapping time; maintenance
 * must run at least once each TTL. This is duplicate suppression, not crypto
 * authentication or protection against malicious replay/session changes. */
static inline void flux_net_expire(flux_net_state_t*s,uint32_t now){
    if(s)for(unsigned i=0;i<FLUX_NET_PEERS;i++)
        if(s->peer[i].session&&now-s->peer[i].heard_ms>=FLUX_PRESENCE_TTL_MS)s->peer[i].session=0;
}
static inline int flux_net_accept(flux_net_state_t*s,flux_presence_t*p,const flux_net_frame_t*f,
                                  const uint8_t local[8],uint32_t hz,uint32_t now){
    if(!s||!p||!hz||!flux_net_valid(f)||!flux_presence_call_valid(local)||flux_net_equal(local,f->from))return FLUX_NET_INVALID;
    flux_net_expire(s,now);
    flux_presence_expire(p,now);
    unsigned slot=FLUX_NET_PEERS,oldest=0;uint32_t age=0;
    for(unsigned i=0;i<FLUX_NET_PEERS;i++){
        flux_net_peer_t*e=&s->peer[i];
        if(!e->session){if(slot==FLUX_NET_PEERS)slot=i;continue;}
        if(e->session==f->session&&flux_net_equal(e->call,f->from)){
            unsigned delta=(uint16_t)(f->seq-e->seq);
            if(!delta||delta>=32768u)return FLUX_NET_DUPLICATE;
            slot=i;break;
        }
        if(now-e->heard_ms>=age){age=now-e->heard_ms;oldest=i;}
    }
    if(slot==FLUX_NET_PEERS)slot=oldest;
    flux_net_peer_t*e=&s->peer[slot];
    e->session=f->session;e->seq=f->seq;e->caps=f->caps;e->heard_ms=now;e->hz=hz;
    for(unsigned i=0;i<8;i++)e->call[i]=f->from[i];
    (void)flux_presence_heard(p,f->from,hz,now,FLUX_PRESENCE_PACKET);
    return f->kind==FLUX_NET_CALL&&flux_net_equal(local,f->to)?FLUX_NET_ADDRESSED:FLUX_NET_HEARD;
}
#endif
