/* Polar SSB with the external PA biased on: held-FSK phase plus a joint REG36
 * (APC target, driver) amplitude word every slot. 446 MHz dummy load, K6B, needs
 * the K6_SSB_PAON_BENCH lab host. The including file defines SP_N, SP_SLOT_TICKS,
 * SP_LEAD_TICKS, SP_LEASE, SP_REST, sp_ph[], sp_am[] (driver index, 8 a word), sp_ap[]
 * (APC index, one per 2 slots) and their tables sp_drv[], sp_apc[].
 * Held symbol setup is ssb_fsk_speech_paon.c's. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#ifndef SP_CHIP
#define SP_CHIP 0x4829u   /* bench K6; the Orange is 0x4819 with PA-off word 0x7f */
#define SP_OFF 0x22u
#endif
static const uint8_t regs[] = {0x3f, 0x58, 0x59, 0x5a, 0x5b, 0x5c, 0x5d, 0x70, 0x72};
static const uint16_t vals[] = {0x8000, 0x00e1, 0x0008, 0xffff, 0xffff, 0x5625, 0x4100, 0x0080, 0x3065};
static int keyed(const k6_api_t *a) { return (a->fd_read(0x30) & 2u) != 0; }
static int safe(const k6_api_t *a) { return keyed(a) && !a->key_down() && !km_power_switch_off(); }
static int hold(const k6_api_t *a, unsigned us) {
  while (us) {
    unsigned n = us > 2000u ? 2000u : us;
    if (!safe(a)) return -1;
    a->delay_us(n);
    us -= n;
  }
  return 0;
}
static int cmd(const k6_api_t *a, uint8_t r, uint16_t v) { return !safe(a) || a->fd_write(r, v) || !keyed(a); }
static int wr(const k6_api_t *a, uint8_t r, uint16_t v) { return cmd(a, r, v) || a->fd_read(r) != v; }
static int until(const k6_api_t *a, uint16_t due) {
  int16_t d;
  while ((d = (int16_t)((uint16_t)a->ticks() - due)) < 0) a->delay_us(15u);
  return d;
}
int k6_main(const k6_api_t *a) {
  uint16_t saved[9], last = SP_REST, late = 0;
  unsigned i;
  int r = -4, mod = 0, bad = 0;
  if (!a || a->abi != 1 || a->rx_hz() != 446000000u || a->fd_read(0) != SP_CHIP || a->key_down() ||
      km_power_switch_off() || keyed(a) || (a->fd_read(0x3f) & 0xa000u) ||
      (SP_CHIP == 0x4829u && (a->fd_read(0x58) || a->fd_read(0x59) || a->fd_read(0x70))) || KM_RSSI_DBM(a->fd_read(0x67)) >= -90)
    return -1;
  if (a->tx_on(SP_LEASE)) return -3;
  if (hold(a, 40000) || a->tx_pa(0) || a->fd_read(0x36) != SP_OFF) goto out;
  for (i = 0; i < 9; i++) saved[i] = a->fd_read(regs[i]);
  mod = 1;
  if (cmd(a, 0x02, 0)) goto out;
  for (i = 0; i < 9; i++)
    if (wr(a, regs[i], vals[i])) goto out;
  if (cmd(a, 0x59, 0x8008) || wr(a, 0x59, 0x0008)) goto out;
  for (i = 0; i < 33; i++)
    if (cmd(a, 0x5f, 0xffff)) goto out;
  /* From the second FSK run after boot the first FIFO word goes out as zeros: at 100 baud
   * that is a 160 ms sign flip. Let it, and the sync word, pass at 1200 baud, then slow the
   * clock so the remaining all-ones words hold the symbol for over 4 s. */
  if (cmd(a, 0x59, 0x0808) || hold(a, 100000) || wr(a, 0x72, 0x0400) ||
      wr(a, 0x70, (uint16_t)(0x80u | sp_ph[0]))) goto out;
  /* The first REG36 write runs the host's full check and arms its fast path. */
  if (a->fd_write(0x36, SP_REST) || hold(a, 60000)) { r = -10; goto out; }
  uint16_t due = (uint16_t)(a->ticks() + 20u);
  for (i = 0; i < SP_N; i++, due = (uint16_t)(due + SP_SLOT_TICKS)) {
    uint16_t c = (uint16_t)(sp_apc[(sp_ap[i >> 4] >> ((i >> 1 & 7u) * 4u)) & 15u] << 8 |
                          sp_drv[(sp_am[i >> 3] >> ((i & 7u) * 4u)) & 15u]);
    if (until(a, (uint16_t)(due - SP_LEAD_TICKS)) > 2) { r = -8; goto out; }
    if (c != last && a->fd_write(0x36, c)) { r = -11; goto out; }
    last = c;
    if (until(a, due) > 1) late++;
    if (a->fd_write(0x70, (uint16_t)(0x80u | sp_ph[i]))) { r = -12; goto out; }
    if ((i & 63u) == 1u && (a->key_down() || km_power_switch_off())) goto out;
  }
  r = late > SP_N / 10u ? -9 : 96;
out:
  if (a->tx_pa(0) || !keyed(a)) { a->tx_off(); return -6; }
  if (mod) {
    static const uint16_t stop[][2] = {{0x59, 0x0008}, {0x59, 0x8008}, {0x59, 0x0008}, {0x3f, 0}, {0x02, 0}};
    for (i = 0; i < 5; i++) bad |= a->fd_write((uint8_t)stop[i][0], stop[i][1]);
    for (i = 9; i > 0; i--)
    {
      /* The 0x4819 host arms FSK receive in REG59: leave that to its own return to receive. */
      uint16_t v = SP_CHIP != 0x4829u && i == 3 ? 0x0008 : saved[i - 1];
      if (!keyed(a) || a->fd_write(regs[i - 1], v) || (SP_CHIP == 0x4829u && a->fd_read(regs[i - 1]) != v)) bad = 1;
    }
  }
  a->tx_off();
  a->say(r == 96 ? "polar PA-on ok" : "polar PA-on stopped");
  return bad ? -5 : r;
}
