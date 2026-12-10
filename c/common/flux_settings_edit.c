/* SPDX-License-Identifier: MIT */
#include "flux_settings_edit.h"
_Static_assert(sizeof(flux_settings_edit_t)==24,"editor ABI");
static const uint8_t widths[]={0,7,3,6,6,16,6,6,7};
static const uint8_t dots[]={0,3,1,0,0,0,3,2,3};
static const char *const chars[]={" ",",.?1","ABCabc2","DEFdef3","GHIghi4","JKLjkl5","MNOmno6","PQRSpqrs7","TUVtuv8","WXYZwxyz9"};
static int is_text(const flux_settings_edit_t *s){return s->kind>=3&&s->kind<=5;}
static int valid(const flux_settings_edit_t *s){return s&&s->kind>=1&&s->kind<=8&&s->width==widths[s->kind]&&s->len<=s->width&&s->cursor<=s->width;}
void flux_edit_begin(flux_settings_edit_t *s,uint32_t id,const uint8_t *initial,uint32_t n,uint32_t negative){
    if(!s)return;
    *s=(flux_settings_edit_t){0};s->pending=255;
    uint32_t k=flux_setting_editor(id);
    if(k<1||k>8)return;
    s->kind=k;s->width=widths[k];s->negative=(k>=7&&negative!=0);
    if(is_text(s)&&initial){
        while(s->cursor<s->width&&s->cursor<n&&initial[s->cursor]){
            s->buf[s->cursor]=initial[s->cursor];s->cursor++;
        }
    }
}
static void finalize(flux_settings_edit_t *s){
    if(s->pending!=255){if(s->cursor<s->width)s->cursor++;s->pending=255;}
}
void flux_edit_tick(flux_settings_edit_t *s){
    if(valid(s)&&is_text(s)&&s->pending!=255&&++s->ticks>=60)finalize(s);
}
uint32_t flux_edit_event(flux_settings_edit_t *s,uint32_t key){
    if(!valid(s))return FLUX_EDIT_CANCEL;
    if(!is_text(s)){
        if(key<=9){
            if(s->len<s->width)s->buf[s->len++]=key;
            if(s->kind<7&&s->len==s->width)return FLUX_EDIT_COMMIT;
        }else if(key==FLUX_EDIT_MENU)return FLUX_EDIT_COMMIT;
        else if(key==FLUX_EDIT_EXIT){if(!s->len)return FLUX_EDIT_CANCEL;s->len--;}
        else if(key==FLUX_EDIT_STAR&&s->kind>=7)s->negative^=1;
        return FLUX_EDIT_CONTINUE;
    }
    if(key<=9){
        const char *table=chars[key];
        if(s->pending==key&&s->cursor<s->width){
            unsigned limit=0;while(table[limit])limit++;
            unsigned i=s->index+1;if(i>=limit)i=0;
            s->index=i;s->buf[s->cursor]=table[i];
        }else{
            finalize(s);
            if(s->cursor<s->width){
                for(unsigned i=s->width-1;i>s->cursor;i--)s->buf[i]=s->buf[i-1];
                s->buf[s->cursor]=table[0];s->pending=key;s->index=0;
            }
        }
        s->ticks=0;
    }else if(key==FLUX_EDIT_MENU){finalize(s);return FLUX_EDIT_COMMIT;}
    else if(key==FLUX_EDIT_EXIT){
        unsigned last=s->width;while(last&&!s->buf[last-1])last--;
        if(!last)return FLUX_EDIT_CANCEL;
        finalize(s);
        if(s->cursor){
            for(unsigned i=s->cursor-1;i+1<s->width;i++)s->buf[i]=s->buf[i+1];
            s->buf[s->width-1]=0;s->cursor--;
        }
    }else if(key==FLUX_EDIT_UP||key==FLUX_EDIT_DOWN){
        finalize(s);
        if(key==FLUX_EDIT_UP){if(s->cursor)s->cursor--;}
        else{unsigned last=s->width;while(last&&!s->buf[last-1])last--;s->cursor=s->cursor<last?(unsigned)s->cursor+1u:last;}
    }
    return FLUX_EDIT_CONTINUE;
}
uint32_t flux_edit_value(const flux_settings_edit_t *s){
    if(!valid(s)||is_text(s))return 0;
    uint32_t v=0;for(unsigned i=0;i<s->width;i++)v=v*10+(i<s->len?s->buf[i]:0);
    return v;
}
uint32_t flux_edit_display(const flux_settings_edit_t *s,uint8_t out[16]){
    if(!valid(s)||!out)return 0;
    unsigned n=0;
    if(is_text(s)){
        for(unsigned i=0;i<s->width;i++){uint8_t c=s->buf[i];out[n++]=(c==0||c==255)?' ':c;}
    }else{
        for(unsigned i=0;i<s->width;i++){if(i==dots[s->kind])out[n++]='.';out[n++]=i<s->len?'0'+s->buf[i]:'-';}
        if(s->kind==7)out[n++]=s->negative?'S':'N';
        if(s->kind==8)out[n++]=s->negative?'W':'E';
    }
    return n;
}
void flux_edit_text(const flux_settings_edit_t *s,uint8_t *out,uint32_t n){
    if(!valid(s)||!is_text(s)||!out||n!=s->width+1u)return;
    unsigned i=0;for(;i<s->width&&s->buf[i];i++){uint8_t b=s->buf[i];out[i]=s->kind==3&&b>='a'&&b<='z'?b-32:b;}
    for(;i<n;i++)out[i]=0;
}
