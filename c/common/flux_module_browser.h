/* Portable module catalog navigation model, independent of radio hardware.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_MODULE_BROWSER_H
#define FLUX_MODULE_BROWSER_H
#include <stdint.h>
#include "flux_input.h"
typedef struct {
    uint8_t count, selected, first, rows;
} flux_module_browser_t;

static inline void flux_module_browser_init(flux_module_browser_t *b,
                                            unsigned count,unsigned rows){
    b->count=(uint8_t)(count>255u?255u:count);
    b->rows=(uint8_t)(rows>255u?255u:rows);
    b->selected=0;
    b->first=0;
}
static inline void flux_module_browser_reveal(flux_module_browser_t *b){
    if(!b->count||!b->rows){b->selected=b->first=0;return;}
    if(b->selected>=b->count)b->selected=b->count-1;
    if(b->selected<b->first)b->first=b->selected;
    if((unsigned)b->selected>=(unsigned)b->first+b->rows)
        b->first=(uint8_t)(b->selected-b->rows+1);
    unsigned last=b->count>b->rows?b->count-b->rows:0;
    if(b->first>last)b->first=(uint8_t)last;
}
static inline int flux_module_browser_key(flux_module_browser_t *b,uint8_t key){
    if(!b->count||!b->rows||(key!=FLUX_KEY_UP&&key!=FLUX_KEY_DOWN))return 0;
    unsigned p=b->selected;
    unsigned next=key==FLUX_KEY_UP?(p?p-1u:(unsigned)b->count-1u):
                                  (p+1==b->count?0:p+1);
    if(next==p)return 0;
    b->selected=(uint8_t)next;
    flux_module_browser_reveal(b);
    return 1;
}
static inline unsigned flux_module_browser_visible(const flux_module_browser_t*b){
    if(b->first>=b->count)return 0;
    unsigned left=b->count-b->first;
    return left<b->rows?left:b->rows;
}
/* Read-only selection: IDs are provided by the target's catalog adapter. */
static inline unsigned flux_module_browser_id(const flux_module_browser_t*b,
                                               const uint8_t*ids){
    return ids&&b->selected<b->count&&b->rows?ids[b->selected]:255u;
}
/* A deliberate MENU press selects an ID, never a repeat or empty row.
 * This is a request only; target loader must authenticate after handoff. */
static inline unsigned flux_module_browser_launch(const flux_module_browser_t*b,
                                                   const uint8_t*ids,flux_key_event_t e){
    return e.kind==FLUX_KEY_PRESS && e.key==FLUX_KEY_MENU ?
           flux_module_browser_id(b,ids):255u;
}
#endif
