/* K6 experiment 40: TX-27B RX-only idle REG51 baseline probe (Stage A).
 *
 * RX-ONLY diagnostic. One-shot, LOADABLE_MODULE, class BOUNDED_TX envelope,
 * Stage A performs no transmission: this translation unit never calls
 * fd_write, tx_on, tx_pa, fsk_tx_send, afsk_tx_send, fsk_configured,
 * fsk_async, tune, or mic_stream. Verified offline by
 * tools/k6_exp_40_bench.py --check-source (tests/test_k6_exp_40_bench.py).
 *
 * What it does: while RX idle, reads FD6818 registers REG51, REG08, REG52,
 * REG70/71 and REG30 twice via fd_read (API level 2), emits exact hex words
 * on say lines, and returns +22 when the two reads agree. An idle nonzero
 * REG51 is an OBSERVATION (reported, return still +22), never a failure:
 * the old `#20` guard `if (old51 != 0) return -13` is deliberately absent.
 *
 * Fail-closed returns: -15 loader/chip mismatch (bad api/ABI/level),
 * -2 refused (key held / power switch open at entry), -13 inconclusive
 * (the two reads disagree: no baseline claim). No RF result exists here.
 *
 * Inert by default: install performs no activity; all sampling happens only
 * inside this single k6_main run. Finite-work: at most 12 fd_read calls plus
 * one short delay; no loops keyed on radio state, no watchdog needed because
 * no TX path exists to watch. Stage B (guarded TX) is NOT authorized by this
 * module and needs a separate source, manifest, review and lease.
 *
 * API: declares K6_MODULE_LEVEL 2 (fd_read/delay_us/say only), runtime
 * checks abi==1 and 2<=level<=29 (installed target ceiling). Never touches
 * the level-26..30 tails (mode_info/mailbox/resource/mic): no reinterpreted
 * pointers, compatible with the API29 dev-radio slot warning in k6_mod.h.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"

K6_MODULE_NAME("EXP40 PROBE");

#define EXP40_OK 22
#define EXP40_E_REFUSED (-2)
#define EXP40_E_INCONCLUSIVE (-13)
#define EXP40_E_MISMATCH (-15)

#define EXP40_MAX_LEVEL 29

/* Registers sampled twice while RX idle. */
#define EXP40_R51 0x51u
#define EXP40_R08 0x08u
#define EXP40_R52 0x52u
#define EXP40_R70 0x70u
#define EXP40_R71 0x71u
#define EXP40_R30 0x30u

static char exp40_hex(uint8_t v) { return (char)(v < 10 ? '0' + v : 'A' + (v - 10)); }

/* Append " XX..." style "RR=VVVV " groups; line must stay under 60 chars. */
static void exp40_put(char *p, unsigned *at, uint8_t reg, uint16_t val) {
  unsigned i = *at;
  p[i++] = (char)exp40_hex((uint8_t)(reg >> 4));
  p[i++] = (char)exp40_hex((uint8_t)(reg & 15));
  p[i++] = '=';
  p[i++] = (char)exp40_hex((uint8_t)(val >> 12));
  p[i++] = (char)exp40_hex((uint8_t)((val >> 8) & 15));
  p[i++] = (char)exp40_hex((uint8_t)((val >> 4) & 15));
  p[i++] = (char)exp40_hex((uint8_t)(val & 15));
  p[i++] = ' ';
  p[i] = 0;
  *at = i;
}

int k6_main(const k6_api_t *a) {
  uint16_t a51, a08, a52, a70, a71, a30;
  uint16_t b51, b08, b52, b70, b71, b30;
  char line[60];
  unsigned at;
  if (!a || a->abi != (uint16_t)KM_ABI || a->level < (uint16_t)K6_MODULE_LEVEL ||
      a->level > (uint16_t)EXP40_MAX_LEVEL || !a->say || !a->fd_read || !a->delay_us ||
      !a->key_down)
    return EXP40_E_MISMATCH;
  if (a->key_down() || km_power_switch_off())
    return EXP40_E_REFUSED;
  /* First read while RX idle. */
  a51 = a->fd_read(EXP40_R51);
  a08 = a->fd_read(EXP40_R08);
  a52 = a->fd_read(EXP40_R52);
  a70 = a->fd_read(EXP40_R70);
  a71 = a->fd_read(EXP40_R71);
  a30 = a->fd_read(EXP40_R30);
  a->delay_us(2000);
  /* Second read; stability is the only claim this module makes. */
  b51 = a->fd_read(EXP40_R51);
  b08 = a->fd_read(EXP40_R08);
  b52 = a->fd_read(EXP40_R52);
  b70 = a->fd_read(EXP40_R70);
  b71 = a->fd_read(EXP40_R71);
  b30 = a->fd_read(EXP40_R30);
  line[0] = 'E';
  line[1] = 'X';
  line[2] = 'P';
  line[3] = '4';
  line[4] = '0';
  line[5] = ' ';
  line[6] = 'A';
  line[7] = ' ';
  line[8] = 0;
  at = 8;
  exp40_put(line, &at, EXP40_R51, a51);
  exp40_put(line, &at, EXP40_R08, a08);
  exp40_put(line, &at, EXP40_R52, a52);
  a->say(line);
  line[6] = 'B';
  line[8] = 0;
  at = 8;
  exp40_put(line, &at, EXP40_R51, b51);
  exp40_put(line, &at, EXP40_R08, b08);
  exp40_put(line, &at, EXP40_R52, b52);
  a->say(line);
  line[6] = 'A';
  line[8] = 0;
  at = 8;
  exp40_put(line, &at, EXP40_R70, a70);
  exp40_put(line, &at, EXP40_R71, a71);
  exp40_put(line, &at, EXP40_R30, a30);
  a->say(line);
  line[6] = 'B';
  line[8] = 0;
  at = 8;
  exp40_put(line, &at, EXP40_R70, b70);
  exp40_put(line, &at, EXP40_R71, b71);
  exp40_put(line, &at, EXP40_R30, b30);
  a->say(line);
  if (a51 != b51 || a08 != b08 || a52 != b52 || a70 != b70 || a71 != b71 || a30 != b30) {
    a->say("EXP40 INCONCLUSIVE RETRY=BLOCKED");
    return EXP40_E_INCONCLUSIVE;
  }
  if (a51 != 0)
    a->say("EXP40 REG51 STABLE NONZERO NORMAL");
  else
    a->say("EXP40 REG51 STABLE ZERO");
  return EXP40_OK;
}
