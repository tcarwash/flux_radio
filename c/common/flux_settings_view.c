/* SPDX-License-Identifier: MIT */
#include "flux_settings_view.h"
static char *str(char *p,const char *s){while(*s)*p++=*s++;return p;}
static char *num(char *p,uint32_t n,unsigned width){char b[10];unsigned k=0;do{b[k++]=(char)('0'+n%10);n/=10;}while(n);while(k<width)b[k++]='0';while(k)*p++=b[--k];return p;}
static char *signed_num(char *p,int32_t n,int plus){if(n<0)*p++='-';else if(plus)*p++='+';return num(p,n<0?0u-(uint32_t)n:(uint32_t)n,1);}
static char *pair(char *p,uint32_t a,uint32_t b,unsigned width){p=num(p,a,1);*p++='.';return num(p,b,width);}
int flux_settings_format(unsigned field,int32_t v,uint32_t aux,char out[FLUX_SETTINGS_VALUE_BYTES]){char *p=out;const char *s=0;
    if(!out || field>=FLUX_SETTING_COUNT)return -1;
    switch(field){
case FLUX_SETTING_Tdr:case FLUX_SETTING_BusyLock:case FLUX_SETTING_TxForbid:case FLUX_SETTING_Beep:case FLUX_SETTING_ActionBeep:case FLUX_SETTING_Tail:case FLUX_SETTING_BootSnd:case FLUX_SETTING_Vox:case FLUX_SETTING_AprsDevInfo:case FLUX_SETTING_AprsBatVolt:s=v?"ON":"OFF";break;
case FLUX_SETTING_BootMode:s=v==1?"VOLT":v==2?"MSG":v==3?"LOGO":"NONE";break;
case FLUX_SETTING_Roge:s=v==1?"ROGER":v==2?"MDC1200":"OFF";break;
case FLUX_SETTING_AutoLk:s=v==1?"5S":v==2?"10S":v==3?"15S":"OFF";break;
case FLUX_SETTING_Abr:s=v==1?"5S":v==2?"10S":v==3?"15S":v==4?"20S":"OFF";break;
case FLUX_SETTING_Wn:s=v?"NARROW":"WIDE";break;
case FLUX_SETTING_TxPr:s=v==1?"MID":v==2?"LOW":v==3&&aux?"EL":"HIGH";break;
case FLUX_SETTING_ScanMd:s=v==0?"TIME":v==2?"STOP":"CARR";break;
case FLUX_SETTING_ChDisp:s=v==1?"NAME":v==2?"NAME+F":"FREQ";break;
case FLUX_SETTING_BkIn:s=v==1?"SEMI":v==2?"FULL":"OFF";break;
case FLUX_SETTING_AprsPath:s=v==1?"WIDE2-2":v==2?"ARISS":v==3?"DIRECT":"W1-1,W2-1";break;
case FLUX_SETTING_AprsPower:s=v==1?"MID":v==2?"HIGH":"LOW";break;
case FLUX_SETTING_Step:p=pair(p,aux/100,aux%100,2);s="k";break;
case FLUX_SETTING_BattCal:p=pair(p,aux/100,aux%100,2);s="V";break;
case FLUX_SETTING_VoxDly:p=pair(p,((uint32_t)v+5u)/10,((uint32_t)v+5u)%10,1);s="S";break;
case FLUX_SETTING_Rptrl:if(v){p=signed_num(p,(int32_t)((uint32_t)v*100u),0);s="MS";}else s="OFF";break;
case FLUX_SETTING_Rtone:p=num(p,aux,1);s="Hz";break;
case FLUX_SETTING_Scrm:case FLUX_SETTING_Save:if(v)p=signed_num(p,v,0);else s="OFF";break;
case FLUX_SETTING_Offse:p=pair(p,(uint32_t)v/1000000,(uint32_t)v%1000000/100,4);break;
case FLUX_SETTING_Rit:if(v)p=signed_num(p,(int32_t)((uint32_t)v*10u),1);else *p++='0';s="Hz";break;
case FLUX_SETTING_AprsFreq:p=pair(p,(uint32_t)v/1000000,(uint32_t)v%1000000/1000,3);break;
case FLUX_SETTING_AprsSsid:*p++='-';p=signed_num(p,v,0);break;
#ifndef FLUX_SETTINGS_LEGACY_VIEW
case FLUX_SETTING_RxCts:case FLUX_SETTING_TxCts:
    if(aux==0){s="OFF";break;}
    if(aux==1){p=pair(p,(uint32_t)v/10,(uint32_t)v%10,1);s="Hz";break;}
    if(aux==2||aux==3){
        uint32_t n=(uint32_t)v;char b[11];unsigned k=0;
        *p++='D';do{b[k++]=(char)('0'+(n&7));n>>=3;}while(n);
        while(k<3){b[k++]='0';}
        while(k){*p++=b[--k];}
        *p++=aux==3?'I':'N';break;
    }
    return -1;
case FLUX_SETTING_AprsLat:case FLUX_SETTING_AprsLon:{
    if(v==INT32_MAX){s="----";break;}
    uint32_t av=v<0?0u-(uint32_t)v:(uint32_t)v;
    if(v<0)*p++='-';
    p=num(p,av/100000,1);*p++='*';
    uint32_t m=(av%100000)*60;
    p=num(p,m/100000,2);*p++='.';p=num(p,m%100000/1000,2);
    *p++=39;break;
}
case FLUX_SETTING_ChipId:
    p=str(p,"0x");for(int sh=12;sh>=0;sh-=4)*p++="0123456789ABCDEF"[((uint32_t)v>>sh)&15];break;
case FLUX_SETTING_Reset: if(aux)s="Sure? MENU";break;
#endif
default:p=signed_num(p,v,0);break;
}if(s)p=str(p,s);return (int)(p-out);}
