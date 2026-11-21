/* FD6818B MICIN API26 bring-up.
   Default: RX-only fail-closed callback probe. No TX or RF output.
   Separately armed bench wrapper includes this file for a single short
   module-TX / immediate PA-off / ADC-toggle / filter-RMW / cleanup trial.
   Does not generate or sample any analog microphone waveform.
   Internal TX start briefly enables LOW-power RF until PA-off: bench use only.
   SPDX-License-Identifier: MIT */
#ifndef K6_MODULE_LEVEL
#define K6_MODULE_LEVEL 26
#endif
#include "../k6_mod.h"
#ifndef MICIN_STATE_TX
#define MICIN_STATE_TX 0
#endif
#ifndef MICIN_STATE_BENCH_ACK
#define MICIN_STATE_BENCH_ACK 0
#endif
#if MICIN_STATE_TX && !MICIN_STATE_BENCH_ACK
#error "Do not arm MICIN TX probe without explicit bench acknowledgement"
#endif
#define CHIP_ID 0x4829u
#define TARGET_HZ 433500000u
#define RX_STATE 0xBFF1u
#define TX_NO_MIC 0xC1FAu
#define TX_WITH_MIC 0xC1FEu
#define REG_FILTER 0x2Bu

int k6_main(const k6_api_t *a) {
  uint16_t r30, filter, dc;
  if (!a || a->abi != 1 || a->level < 26) return -3;
  if (a->fd_read(0)!=CHIP_ID) return -6;
  if (a->rx_hz()!=TARGET_HZ || a->key_down()) return -2;
  r30=a->fd_read(0x30);
  filter=a->fd_read(REG_FILTER);
  dc=a->fd_read(0x7E);
  if (r30!=RX_STATE || filter!=0x0300u) return -7;
  if (a->micin_tx(1)!=-1) return -8;
  if (a->fd_read(0x30)!=r30 || a->fd_read(REG_FILTER)!=filter ||
      a->fd_read(0x7E)!=dc) return -9;
  a->say("MICIN26: RX gate blocks enable; regs unchanged");
#if !MICIN_STATE_TX
  a->say("MICIN26: RX only; no RF");
  return 1;
#else
  int tx=0, mic=0, filt=0, ret=1;
  uint16_t before=0, dc_tx=0;
  /* The module transmitter uses Power::Low, no subaudio, 70-cm FCC
     band-locked TX. It is NOT entirely RF-silent: tx_on briefly keys
     the PA before tx_pa(0), so only run on an attended bench. */
  if (KM_RSSI_DBM(a->fd_read(0x67)) >= -85) return -10;
  a->delay_us(20000);
  if (a->key_down() || KM_RSSI_DBM(a->fd_read(0x67)) >= -85) return -10;
  if (a->tx_on(300)!=0) return -11;
  tx=1;
  if (a->tx_pa(0)<0) {ret=-12;goto done;}
  if ((a->fd_read(0x36)&0x0080u)!=0) {ret=-13;goto done;}
  if (a->fd_read(0x30)!=TX_NO_MIC) {ret=-14;goto done;}
  dc_tx=a->fd_read(0x7E);
  if (a->micin_tx(1)!=0) {ret=-15;goto done;}
  mic=1;
  if (a->fd_read(0x30)!=TX_WITH_MIC) {ret=-16;goto done;}
  before=a->fd_read(REG_FILTER);
  if (a->fd_write(REG_FILTER,(uint16_t)(before|7u))!=0) {ret=-17;goto done;}
  filt=1;
  if (a->fd_read(REG_FILTER)!=(uint16_t)(before|7u)) {ret=-18;goto done;}
  /* 20 ms to inspect/read the new ADC state with PA disabled. */
  a->delay_us(20000);
  if (a->key_down() || a->fd_read(0x30)!=TX_WITH_MIC ||
      a->fd_read(0x7E)!=dc_tx ||
      (a->fd_read(0x36)&0x0080u)!=0) {ret=-19;goto done;}
done:
  (void)a->tx_pa(0);
  if (filt) {
    if (a->fd_write(REG_FILTER,before)!=0 ||
        a->fd_read(REG_FILTER)!=before) ret=-20;
  }
  if (mic) {
    if (a->micin_tx(0)!=0 ||
        a->fd_read(0x30)!=TX_NO_MIC) ret=-21;
  }
  if (tx) a->tx_off();
  if (a->fd_read(0x30)!=RX_STATE || a->fd_read(0x7E)!=dc ||
      a->fd_read(REG_FILTER)!=filter) ret=-22;
  if (ret==1) a->say("MICIN26: PA OFF, MIC+AF toggled, RX OK");
  else a->say("MICIN26: abort; check TX/RX and regs");
  return ret;
#endif
}
