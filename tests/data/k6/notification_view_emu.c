/* EXPLICIT SIMULATOR-ONLY fixture: visual test of the future radio inbox.
 * Synthetic host and RF events are seeded in module scratch, not received.
 * No resident mailbox callback currently exists. DO NOT PACKAGE AS A MODEM.
 * No TX/PTT, SPI, RF, serial, LED GPIO or power-management access.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "../../../c/k6/mod/k6ui.h"
#include "../../../c/k6/mod/k6_shared_notifications.h"
K6_MODULE_NAME("INBOX DEMO");

static char *trimmed(char *dst,const uint8_t *src,unsigned n) {
  unsigned i;
  for(i=0;i<n && i<UI_COLS;i++) dst[i]=(char)src[i];
  dst[i]=0;
  return dst;
}

static void view(ui_t *ui,k6sn_box_t *box,unsigned selected,const char *feedback) {
  k6sn_notice_t n;
  char line[UI_COLS+1],*p;
  ui_text(ui,0,"INBOX DEMO / NO LIVE");
  if (!box->count || k6sn_get(box,selected,&n)!=K6SN_OK) {
    ui_text(ui,1,"NO DEMO NOTICES");
    ui_text(ui,2,"");ui_text(ui,3,"");
  } else {
    p=ui_put(line,"ITEM ");p=ui_dec(p,selected+1,1);p=ui_put(p,"/");
    p=ui_dec(p,box->count,1);p=ui_put(p,"  NEW ");ui_dec(p,box->unread,1);
    ui_text(ui,1,line);
    if (n.kind==K6SN_SYSTEM) ui_text(ui,2,"SYSTEM NOTICE");
    else if (n.kind==K6SN_ERROR) ui_text(ui,2,"SYSTEM ERROR");
    else if (n.kind==K6SN_INBOX) {
      p=ui_put(line,"FROM ");
      for(unsigned i=0;i<8 && n.callsign[i];i++) *p++=(char)n.callsign[i];
      *p=0;
      ui_text(ui,2,line);
    } else ui_text(ui,2,"MODEM STATUS");
    ui_text(ui,3,trimmed(line,n.text,n.length));
  }
  ui_text(ui,4,feedback);
  ui_text(ui,5,"U/D 1ACK 2OPEN 3R 4X");
  ui_now(ui);
}

int k6_main(const k6_api_t *api) {
  k6sn_box_t box;
  ui_t ui;
  uint32_t seq;
  unsigned selected=0;
  uint8_t intent;
  char feedback[UI_COLS+1];
  static const uint8_t call[8]={'K','7','A','B','C',0,0,0};
  int k,rc;
  if (!api || api->abi!=1 || api->level<6) return -3;
  ui_begin(&ui,api,"INBOX UI TEST","SYNTHETIC DATA ONLY");
  if (!ui.on) return -4;
  ui_release(&ui);
  k6sn_init(&box);
  if (k6sn_publish(&box,0,0,K6SN_ERROR,K6SN_ACT_RECHECK,1,0,
                   (const uint8_t*)"SERIAL BUSY",11,1,60000,&seq)!=0) return -6;
  if (k6sn_publish(&box,0,0x200,K6SN_INBOX,K6SN_ACT_OPEN,0,call,
                   (const uint8_t*)"CQ TEST MESSAGE",15,2,60000,&seq)!=0) return -7;
  if (k6sn_publish(&box,0,0x201,K6SN_MODEM,K6SN_ACT_ACK,0,0,
                   (const uint8_t*)"MODEM RX READY",14,3,60000,&seq)!=0) return -8;
  ui_put(feedback,"1ACK 2OPEN 3R 4DEL");
  view(&ui,&box,selected,feedback);
  api->say("notif ui synthetic start");
  for(;;) {
    k=ui_key(&ui);
    if (!k) {api->delay_us(10000);continue;}
    if(k=='X') break;
    if (k=='U'||k=='D') {
      if (box.count) {
        if(k=='D') selected=(selected+1>=box.count)?0:selected+1;
        else selected=selected?selected-1:box.count-1;
      }
      ui_put(feedback,"SELECT ONLY");
    } else if(k=='1'||k=='2'||k=='3'||k=='4') {
      k6sn_notice_t n;
      uint8_t requested=k=='1'?K6SN_ACT_ACK:
                         k=='2'?K6SN_ACT_OPEN:
                         k=='3'?K6SN_ACT_RECHECK:K6SN_ACT_DISMISS;
      if (!box.count || k6sn_get(&box,selected,&n)) continue;
      rc=k6sn_user_action(&box,n.sequence,requested,1,&intent);
      if(rc==K6SN_OK) {
        if(intent==K6SN_ACT_ACK) api->say("notif intent ack");
        if(intent==K6SN_ACT_OPEN) api->say("notif intent open");
        if(intent==K6SN_ACT_RECHECK) api->say("notif intent recheck");
        if(intent==K6SN_ACT_DISMISS) api->say("notif intent dismiss");
        ui_put(feedback,"INTENT ONLY: NO RUN");
        if(selected>=box.count && box.count) selected=box.count-1;
      } else {
        api->say("notif denied");
        ui_put(feedback,"ACTION NOT ALLOWED");
      }
    } else continue;
    view(&ui,&box,selected,feedback);
  }
  api->say("notif ui synthetic exit");
  return 0;
}
