/* Small canonical little-endian wire helpers, no allocation. MIT */
#ifndef FLUX_WIRE_H
#define FLUX_WIRE_H
#include <stdint.h>
static inline unsigned flux_get16(const uint8_t*p){return p[0]|((unsigned)p[1]<<8);}
static inline uint32_t flux_get32(const uint8_t*p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
static inline void flux_put16(uint8_t*p,unsigned v){p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
static inline void flux_put32(uint8_t*p,uint32_t v){for(unsigned i=0;i<4;i++)p[i]=(uint8_t)(v>>(8*i));}
static inline uint32_t flux_crc32(const uint8_t*p,unsigned n){
    uint32_t c=~0u;
    while(n--){c^=*p++;for(unsigned j=0;j<8;j++)c=(c>>1)^(0xedb88320u&-(c&1u));}
    return ~c;
}
static inline unsigned flux_crc16(const uint8_t*p,unsigned n){
    unsigned c=65535u;
    while(n--){c^=(unsigned)*p++<<8;for(unsigned j=0;j<8;j++)c=((c<<1)^((c&0x8000u)?0x1021u:0))&65535u;}
    return c;
}
#endif
