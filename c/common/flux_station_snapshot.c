#include "flux_station_snapshot.h"
static uint32_t get32(const uint8_t*p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static void put32(uint8_t*p,uint32_t v){
    for(unsigned i=0;i<4;i++)p[i]=(uint8_t)(v>>(8u*i));
}
static uint32_t checksum(const uint8_t*p){
    uint32_t c=~0u;
    for(unsigned i=0;i<20;i++){
        c^=p[i];
        for(unsigned j=0;j<8;j++)c=(c>>1)^(0xedb88320u&-(c&1u));
    }
    return ~c;
}
static int step_index(uint32_t hz){
    return hz==5000u?0:hz==10000u?1:hz==25000u?2:-1;
}
static int vfo_ok(const flux_station_snapshot_t*s,const flux_vfo_range_t*r,unsigned nr){
    return s&&s->active<2&&step_index(s->step_hz)>=0&&
        flux_vfo_valid(s->hz[0],r,nr)&&flux_vfo_valid(s->hz[1],r,nr);
}
static int light_ok(unsigned sec,const uint16_t*l,unsigned nl){
    if(sec==FLUX_STATION_LIGHT_UNSET)return 1;
    if(!l||nl>16)return 0;
    for(unsigned i=0;i<nl;i++)if(l[i]==sec)return 1;
    return 0;
}
int flux_station_decode(flux_station_snapshot_t*out,const uint8_t*b,unsigned n,
    const flux_vfo_range_t*r,unsigned nr,const uint16_t*l,unsigned nl){
    if(!out||!b||n!=FLUX_STATION_BYTES||b[0]!='F'||b[1]!='V'||
       b[2]!='S'||b[3]!='1'||b[17]||get32(b+20)!=checksum(b))return -1;
    flux_station_snapshot_t s={{get32(b+4),get32(b+8)},get32(b+12),
                              (uint16_t)(b[18]|((unsigned)b[19]<<8)),b[16]};
    if(!vfo_ok(&s,r,nr)||!light_ok(s.light_seconds,l,nl))return -1;
    *out=s;return 0;
}
int flux_station_encode(uint8_t*b,unsigned n,const flux_station_snapshot_t*s,
    const flux_vfo_range_t*r,unsigned nr,const uint16_t*l,unsigned nl){
    if(!b||n!=FLUX_STATION_BYTES||!vfo_ok(s,r,nr)||!light_ok(s->light_seconds,l,nl))return -1;
    b[0]='F';b[1]='V';b[2]='S';b[3]='1';
    put32(b+4,s->hz[0]);put32(b+8,s->hz[1]);put32(b+12,s->step_hz);
    b[16]=s->active;b[17]=0;b[18]=(uint8_t)s->light_seconds;b[19]=(uint8_t)(s->light_seconds>>8);
    put32(b+20,checksum(b));return 0;
}
int flux_station_apply_vfo(flux_vfo_t*v,const flux_station_snapshot_t*s,
    const flux_vfo_range_t*r,unsigned nr){
    if(!v||!vfo_ok(s,r,nr))return -1;
    flux_vfo_init(v,s->hz[0],s->hz[1]);
    v->active=s->active;v->step_index=(uint8_t)step_index(s->step_hz);
    return 0;
}
