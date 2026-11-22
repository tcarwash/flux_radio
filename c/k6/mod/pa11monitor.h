/* Reversible FD6818B monitor for PA11 RX PCM experiments.
   Extracted from SURF's monitor logic. Does not TX or retune.
   SPDX-License-Identifier: MIT */
#ifndef FLUX_PA11_MONITOR_H
#define FLUX_PA11_MONITOR_H
typedef struct { uint16_t af, sq[4]; } pa11mon_t;
static int pa11mon_open(const k6_api_t *api,pa11mon_t *m) {
  m->af=api->fd_read(0x47);
  m->sq[0]=api->fd_read(0x4D);
  m->sq[1]=api->fd_read(0x4E);
  m->sq[2]=api->fd_read(0x4F);
  m->sq[3]=api->fd_read(0x78);
  /* PA11 signal may be shared with speaker path; keep PB2 off. */
  *(volatile uint32_t *)(uintptr_t)0x48000428u=(1u << 2);
  if (api->fd_write(0x4D,(uint16_t)((m->sq[0]&0xff00u)|0xffu))<0 ||
      api->fd_write(0x4E,(uint16_t)((m->sq[1]&0xff00u)|0xffu))<0 ||
      api->fd_write(0x4F,0x7F7Fu)<0 ||
      api->fd_write(0x78,0x0000u)<0 ||
      api->fd_write(0x47,(uint16_t)((m->af&~0x0f00u)|0x0100u))<0)
    return -1;
  api->delay_us(10000);
  return 0;
}
static void pa11mon_restore(const k6_api_t *api,const pa11mon_t *m) {
  (void)api->fd_write(0x47,m->af);
  (void)api->fd_write(0x4D,m->sq[0]);
  (void)api->fd_write(0x4E,m->sq[1]);
  (void)api->fd_write(0x4F,m->sq[2]);
  (void)api->fd_write(0x78,m->sq[3]);
}
#endif
