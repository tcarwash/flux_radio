/* SPDX-License-Identifier: MIT */
#include "gp0_rx_pcm.h"
static uint32_t divu(uint32_t n,uint32_t d){
    uint32_t q=0,b=1;
    while(d<n && d<=0x3fffffffu){d<<=1;b<<=1;}
    while(b){if(n>=d){n-=d;q|=b;}d>>=1;b>>=1;}
    return q;
}
int grp_init(grp_pcm *s,uint32_t fs,uint8_t frames){
    if(!s||fs<80000||fs>96000||!frames||frames>FSS_MAX_FRAMES)return FSS_INVALID;
    s->fs=fs;s->phase=0;s->density_next=0;s->last_cross=0;s->last_valid=0;
    s->sample_next=0;s->lost_samples=0;s->crossings=0;s->bad_periods=0;
    s->prev=0;s->smooth_hz=0;s->dc_hz=0;s->have_cross=0;s->have_dc=0;
    s->frames=frames;s->fill=0;s->dropping=0;s->read=0;s->count=0;s->fault=0;
    return 0;
}
void grp_fault(grp_pcm *s,int reason){if(s&&!s->fault)s->fault=reason<0?reason:GRX_FAULT;}
static void sample(grp_pcm *s,int16_t value){
    if(s->sample_next==UINT32_MAX){grp_fault(s,GRX_LIMIT);return;}
    unsigned w=s->read+s->count;if(w>=GRP_SLOTS)w-=GRP_SLOTS;
    if(!s->fill){
        s->dropping=s->count==GRP_SLOTS;
        if(!s->dropping)s->first[w]=s->sample_next;
    }
    if(s->dropping)s->lost_samples++;
    else s->pcm[w][s->fill]=value;
    s->sample_next++;
    if(++s->fill==s->frames){
        if(!s->dropping)s->count++;
        s->fill=0;
    }
}
static void density(grp_pcm *s,int32_t x){
    uint32_t n=s->density_next++;
    if(s->prev<0&&x>=0){
        uint32_t t=((n-1u)<<8)+divu((uint32_t)(-s->prev)*256u,(uint32_t)(x-s->prev));
        if(s->have_cross){
            uint32_t period=t-s->last_cross;
            if(period>=900&&period<=2200){
                int32_t hz=(int32_t)divu(s->fs*256u+period/2u,period);
                if(!s->have_dc){s->dc_hz=s->smooth_hz=hz;s->have_dc=1;}
                else {
                    s->smooth_hz+=(hz-s->smooth_hz)/2;
                    s->dc_hz+=(s->smooth_hz-s->dc_hz)/2048;
                }
                s->crossings++;s->last_valid=n;
            }else s->bad_periods++;
        }
        s->last_cross=t;s->have_cross=1;
    }
    s->prev=x;
    /* Loss of a plausible IF is not continuous held audio. */
    if(s->have_dc&&n-s->last_valid>32){s->have_dc=0;s->have_cross=0;}
    s->phase+=GRP_RATE;
    if(s->phase>=s->fs){
        s->phase-=s->fs;
        int32_t v=0;
        if(s->have_dc){
            int32_t e=s->smooth_hz-s->dc_hz;
            uint32_t a=divu((uint32_t)(e<0?-e:e),50);
            v=(e<0?-(int32_t)a:(int32_t)a)*256;
            if(v>32512)v=32512;
            if(v< -32768)v=-32768;
        }
        sample(s,(int16_t)v);
    }
}
int grp_push(grp_pcm *s,const grx_half *h){
    if(!s||!h||!s->frames)return FSS_INVALID;
    if(s->fault)return s->fault;
    if(h->first_density!=s->density_next||s->density_next>UINT32_MAX-GRX_DENSITIES){
        grp_fault(s,GRX_ORDER);return s->fault;
    }
    for(unsigned i=0;i<GRX_DENSITIES;i++)
        if(h->density[i]<-64||h->density[i]>64){grp_fault(s,GRX_FAULT);return s->fault;}
    for(unsigned i=0;i<GRX_DENSITIES&&!s->fault;i++)density(s,h->density[i]);
    return s->fault;
}
int grp_take(grp_pcm *s,uint32_t *first,int16_t *out,uint16_t frames){
    if(!s||!first||!out||!s->frames||frames!=s->frames)return FSS_INVALID;
    if(s->fault)return s->fault;
    if(!s->count)return FSS_EMPTY;
    *first=s->first[s->read];
    for(unsigned i=0;i<frames;i++)out[i]=s->pcm[s->read][i];
    if(++s->read==GRP_SLOTS)s->read=0;
    s->count--;
    return 0;
}
