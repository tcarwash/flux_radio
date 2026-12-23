/* Offline fixture. stdin signed PCM16, stdout indexed blocks, little-endian host.
 * Intentionally no radio or device I/O. */
#include "sample_capture.h"
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
typedef struct { uint32_t next,skip; int done; } replay;
static int open_replay(void *p,const fss_config *cfg) {
    (void)p;return cfg->format==FSS_PCM16&&cfg->frames==64?0:FSS_UNAVAILABLE;
}
static int poll_replay(void *p,uint32_t *first,int16_t *out,uint16_t n) {
    replay *r=p;
    for(;;){
        size_t got=fread(out,sizeof(*out),n,stdin);
        if(got==0&&feof(stdin)){r->done=1;return FSS_EMPTY;}
        if(got!=n)return FSC_IO;
        *first=r->next;r->next+=n;
        if(*first!=r->skip)return 0;
    }
}
static int close_replay(void *p){(void)p;return 0;}
static const fsc_ops ops={open_replay,poll_replay,close_replay};
int main(int argc,char **argv){
    if(argc!=3)return 2;
    replay r={0,(uint32_t)strtoul(argv[2],0,10),0};
    fsc_capture c={0};
    fss_config cfg={(uint32_t)strtoul(argv[1],0,10),64,FSS_PCM16,1};
    int16_t queue[256],scratch[64],out[64];uint32_t lease;fss_block m;
    if(fsc_open(&c,&ops,&r,1,&cfg,queue,256,4,&lease))return 3;
    while(!r.done){
        int rc=fsc_pump(&c,lease,scratch,64);
        if(rc==FSS_EMPTY)continue;
        if(rc||fss_read(&c.queue,lease,&m,out,64))return 4;
        uint32_t header[3]={m.first_frame,m.gap_frames,m.frames};
        if(fwrite(header,sizeof(uint32_t),3,stdout)!=3||fwrite(out,sizeof(int16_t),64,stdout)!=64)return 5;
    }
    return fsc_close(&c,lease)!=0;
}
