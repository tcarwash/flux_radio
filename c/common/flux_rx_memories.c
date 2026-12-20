#include "flux_rx_memories.h"

static uint32_t u32(const uint8_t *p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static unsigned u16(const uint8_t*p){return p[0]|((unsigned)p[1]<<8);}
static uint32_t crc_step(uint32_t crc,const uint8_t*p,unsigned n){
    while(n--){
        crc^=*p++;
        for(unsigned j=0;j<8;j++)crc=(crc>>1)^(0xedb88320u&-(crc&1u));
    }
    return crc;
}
static int record(const uint8_t *b,flux_rx_memory_t *out,
                  const flux_vfo_range_t *ranges,unsigned nranges){
    uint32_t hz=u32(b);
    unsigned src=u16(b+4);
    if(!flux_vfo_valid(hz,ranges,nranges)||src>=FLUX_RX_MEM_LIMIT||
       b[6]>1||b[7])return -1;
    unsigned end=0;
    for(unsigned i=0;i<12;i++){
        unsigned c=b[8+i];
        if(!c)end=1;
        else if(end||c<32||c>126)return -1;
    }
    if(out){
        out->hz=hz;out->source_index=(uint16_t)src;out->skip=b[6];
        for(unsigned i=0;i<12;i++)out->name[i]=(char)b[8+i];
        out->name[12]=0;
    }
    return 0;
}
int flux_rx_mem_open(flux_rx_mem_view_t*out,flux_rx_mem_read_t read,void*ctx,
    uint32_t len,const flux_vfo_range_t*ranges,unsigned nranges){
    if(!out)return -1;
    *out=(flux_rx_mem_view_t){0};
    uint8_t b[FLUX_RX_MEM_RECORD];
    if(!read||!ranges||!nranges||nranges>16||len<FLUX_RX_MEM_HEADER||
       read(ctx,0,b,FLUX_RX_MEM_HEADER))return -1;
    if(b[0]!='F'||b[1]!='R'||b[2]!='M'||b[3]!='1')return -1;
    unsigned count=u16(b+4);
    if(count>FLUX_RX_MEM_LIMIT||u16(b+6)!=FLUX_RX_MEM_RECORD||
       len!=FLUX_RX_MEM_HEADER+count*FLUX_RX_MEM_RECORD)return -1;
    uint32_t expected=u32(b+8),crc=~0u;
    unsigned prev=0;
    for(unsigned i=0;i<count;i++){
        if(read(ctx,FLUX_RX_MEM_HEADER+i*FLUX_RX_MEM_RECORD,b,sizeof b)||
           record(b,0,ranges,nranges))return -1;
        unsigned src=u16(b+4);
        if(i&&src<=prev)return -1;
        prev=src;crc=crc_step(crc,b,sizeof b);
    }
    if(~crc!=expected)return -1;
    *out=(flux_rx_mem_view_t){read,ctx,count};
    return 0;
}
int flux_rx_mem_get(const flux_rx_mem_view_t*v,unsigned index,flux_rx_memory_t*out,
    const flux_vfo_range_t*ranges,unsigned nranges){
    uint8_t b[FLUX_RX_MEM_RECORD];
    if(!v||!v->read||!out||index>=v->count||v->count>FLUX_RX_MEM_LIMIT||
       v->read(v->ctx,FLUX_RX_MEM_HEADER+index*FLUX_RX_MEM_RECORD,b,sizeof b))return -1;
    return record(b,out,ranges,nranges);
}
