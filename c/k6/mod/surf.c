/* surf: band surfing on the K6 (Jeff's idea, 2026-11-08). Receive only.

   The screen is a bargraph of signal strength (Y) across frequency (X): 63 bins, 2 pixels each,
   drawn as the level-6 waterfall bitmap (30 rows of 128 pixels, y = 21-50). The listening
   frequency is always the middle bin (x = 62-63), its bar drawn like the others with a caret
   above it (it blinked until 2026-11-10; Jeff: no purpose), and the scale moves with it. The
   scale is logarithmic out from the middle (Jeff, 2026-11-09 and -10): each bin's step is a
   fixed ratio larger than the one inside it, the 8th bin each side always lands on +-20 kHz
   (the "lens", a quarter of the screen), and the 31st on the span (1 / 3: +-100 kHz to
   +-5 MHz); at +-1 MHz the steps run from 1.5 kHz in the middle to 145 kHz at the edge. Every
   bin reads with the wide filter (the narrow one, 2026-11-09, gave the lens a flat top and a
   lower floor than the rest; Jeff 2026-11-10: wide again). Under the bars an axis line has
   ticks as on log paper, every 5 kHz to 20 kHz, every 10 kHz to 100 kHz, every 100 kHz to 1 MHz
   and every 1 MHz, taller at 20 kHz, 100 kHz and 1 MHz (Jeff: "axis tic marks to help understand
   the frequency intervals"); line 5 labels it "-1M   -20k +20k   +1M" (the span at each end, the
   lens's edges under their ticks). A dot in the top row marks a repeater the explorer saved (its
   table, c/k6/rt.h, read once at the start). Bins outside the band stay empty.

   Remembered peaks (Jeff, 2026-11-11: signals go away when people stop keying): every peak a
   sweep hears gets a caret "^" (4 px wide, 2 tall, XORed over the bars) that each sweep hearing
   it again pushes up 8 px, to 19 px over the floor at most, and that falls slowly the rest of
   the time (A/B: the whole height in about 1 minute at the start, then 5 min, 20 min, 15 s). A
   new peak first needs a settled read SQ_DB over the settled floor (at most NCONF a sweep): a
   quick-read noise bump gets no caret. A caret on the floor is forgotten. The side keys jump to
   the carets, not to what is on the air at the press, so a press never searches: the sweeps go
   on as they were. Up to NPM (128) are kept, 8 B each in the module store's free RAM (about
   4.9 KB is free after the code, so room is not the limit; 128 is two screens' worth of
   carets), for the band only (BAND forgets them; zoom and UP / DOWN keep them, off the screen
   too); with all in use a new one takes the lowest caret's place. The title line has a surfer, the band and its channel step, a fixed gain and the demodulator at
   the far right, line 1 the listening frequency and
   its level in dBm (a settled read), line 5 the axis's labels, or with the bar on a saved
   repeater its call, offset and TX tone ("N0CALL +5.0 103.5").

   Keys (the module scans the keypad itself: the module API has key_down but no key identity;
   the matrix is Aura's src/device/keypad.rs at edf3b98, rows PB0/PB4/PB10/PB11/PB9, columns
   PC13/PC14/PF6/PB14, side keys read with no row driven):
     UP / DOWN       the listening frequency one channel up / down (held: repeats); the scale
                     moves with it, each bin keeping the level of the old bin nearest it
     SIDE1 / SIDE2   (the orange side keys) jump to the nearest caret above / below (on screen or
                     off it), on the channel raster, whether or not it is on the air now; a caret
                     only a coarse outer bin heard is refined after the next read of the lens:
                     the loudest channel within that bin's width. With no caret that way, line 5 says
                     "no peak" and the middle stays
     A/B short       change caret fall speed: 1 min, 5 min, 20 min, 15 s
     A/B long        copy the selected center frequency (even a quiet simplex channel) to
                     VFO B and return to Aura with B active; no TX/repeater tone is set
     BAND            next band: 2m, 1.25m, 70cm, GMRS, marine + NOAA WX, airband (AM, 118-137
                     MHz, receive only); each starts at its centre (MAR/WX: on NOAA weather's
                     162.475, with the marine coast channels below) with its default step and span
     2               toggle the normal spectrum bargraph and a 21-sweep waterfall; the newest
                     completed sweep is at the top and older sweeps scroll down. A retune,
                     zoom or band change resets history to avoid mislabeling frequencies
     #               next channel step: 1, 5, 6.25, 8.33, 10, 12.5, 20, 25, 50, 100 kHz (the middle
                     stays; UP / DOWN then move onto the new raster; BAND resets the step)
     5               the band's centre (MAR/WX: 162.475)
     4               the demodulator: FM, DSB, AM, FM (DSB = the chip's "USB", both sidebands at
                     the zero IF; at the zero IF a steady carrier reads low, so DSB is for
                     listening); the title always shows it, at its far right; BAND resets it
     7 / 9           fixed receiver gain down / up: 0, -7, -12, -17, -22, -27, -33, -45 dB (from
                     auto, 9 starts at the top and 7 at -7); the title shows it ("70cm 25k G-12")
     8               the receiver's own AGC again (the gain leaves the title)
     1 / 3           zoom in / out: the span +-100 kHz, 250 kHz, 500 kHz, 1 MHz, 2.5 MHz, 5 MHz
     *               monitor: audio open on the bar all the time, no sweeping; the chip's own
                     squelch open all the way too (put back on leaving MON and at EXIT)
     0               hold: no refresh sweeps while a signal plays (default: one every 5 s);
                     the carets stop falling while the scan is paused (hold or monitor)
     MENU            say the bar's frequency and level on the serial port
     EXIT            leave (the module waits for the key's release, so the pager doesn't see it)

   One receiver both sweeps and listens, so the module listens first: while the bar's channel
   is quiet it sweeps (audio muted), and every CHK_MS it goes back to the bar for a settled
   read; a signal there SQ_DB over the settled floor opens the audio (REG_47 FM, speaker amp on
   PB2, as dmrdet) and parks on it. It closes HANG_MS after the signal drops, and then sweeps
   again. While parked, a refresh sweep every REFRESH_MS (about 0.3 s of muted audio) keeps the
   bars current, unless hold (0) or monitor is on. A move onto a signal reads only the lens
   before the audio opens; the rest waits for that refresh. Any key cuts a sweep short and the
   screen redraws at once (Jeff, 2026-11-11: jumps and UP / DOWN were slow). Any retune with the audio open turns the
   speaker amp off as well until the bar has settled again (hush): REG_47 muted alone buzzed.

   Levels: sweep reads are quick (SETTLE_US after the tune, as Aura's own spectrum: about 59 %
   of the way in dB from the -173 dBm restart, Phase 0), so the bars are relative: the floor is
   the quartile of the window's bins, each pixel of height about 1.1 quick dB. Bars fall at
   most DECAY_DB a sweep and rise at once. The squelch and line 1 use settled reads (CHECK_US):
   the settled floor is the second lowest of 8 bins' settled reads, measured when the window
   changes and every 30 s of sweeping, and a quieter read of the bar lowers it. The receiver's
   AGC is left alone (dmrdet's frozen gain shifts RSSI by up to 15 dB).

   surfauto.c builds the same module for unattended bench runs: SIDE1 presses itself every
   SURF_AUTO_MS (each caret it lands on says "sel" with a settled read there and the settled
   floor), with no caret above it wraps to the band's bottom, and it leaves after SURF_AUTO_S;
   keys still work. Before it ends it says its last bargraph ("bar 441.2000 1000k lens": the middle and the span, then two lines of a letter a
   bin, tools/k6_screen.py draws them).

   Lines (K6 MOD say ...): "surf 70cm 440.850 25k", "sel 441.2000 -71 -127" (MENU, or the
   bench build's jumps: the bar, its settled dBm, the settled floor), "end sw=N".
   Writes REG_47 and GPIOB bit 2 (speaker), REG_73 bit 4 (the AFC, off on airband), REG_13 and
   REG_7E (fixed gain) and the keypad rows' GPIOB BSRR/BRR bits, all put back.
   Reads the SPI flash (level 5's fl_read), never writes it. No TX. The state (with the bitmap and
   a move's copy of the old scale, ~1.7 KB) and the remembered peaks live in the module store's
   free RAM after the code; the stack holds only calls and locals (tests/test_k6_surf.py measures
   it: it must leave room for Aura's own calls under the module's, which the emulator doesn't
   count: with ~2.1 KB measured, the 2,280 B the K6 gives a module ran out on the radio).
   Returns the sweeps done, -3 (an image below level 6) or -4 (too little free RAM for the state).
   SPDX-License-Identifier: MIT */
#ifndef K6_MODULE_LEVEL
#define K6_MODULE_LEVEL 16
#define K6_MODULE_OPT z
#endif
#include "../k6_mod.h"
#include "../rt.h"
#include "../../../radios/k6/rf_rx.h"
#define SURF_RF_REQUIRED (FLUX_RF_CAP_TUNE | FLUX_RF_CAP_BANDWIDTH | FLUX_RF_CAP_RSSI | \
                          FLUX_RF_CAP_FM | FLUX_RF_CAP_AM | FLUX_RF_CAP_DSB | \
                          FLUX_RF_CAP_GAIN | FLUX_RF_CAP_MONITOR | FLUX_RF_CAP_SPEAKER)
#if (FLUX_RF_RX_CAPS & SURF_RF_REQUIRED) != SURF_RF_REQUIRED
#error "SURF requires the full legacy receive service"
#endif
#ifndef K6_NAME
#define K6_NAME "SURF"   /* its name in the MENU list (a file that includes this one may set its own) */
#endif
#ifdef K6_SCAN_DSP_HOST
/* Scan owns the full SURF engine in MCU flash. The library module is a
 * small launcher: this frees the arena for peaks, DMA and FFT workspace. */
#define k6_main k6_scan_surf_main
#include "../surf_scan.h"
#else
K6_MODULE_NAME(K6_NAME);
#if !defined(SURF_SCRIPT) && !defined(SURF_AUTO_S)
K6_ACTION(K6_ACTION_SURF_OPEN);
#endif
#endif /* !K6_SCAN_DSP_HOST */

#include "../../common/flux_surf_lens.h"
#include "../../common/flux_surf_peaks.h"
#include "../../common/flux_surf_sampling.h"

#define NB 64                   /* bins in the arrays */
#define NV 63                   /* bins on screen: the middle one and 31 each side */
#define C 31                    /* the middle bin, the listening frequency (x = 62-63) */
#define KI 8                    /* the lens's edge: bin C+-8 is +-20 kHz from the middle */
#define U_HZ 2500u              /* the unit of channel steps and spans */
#define L_HZ 500u               /* the unit of every bin's offset (the inner steps are finer) */
#define ROWS 30                 /* bitmap rows (KM_WF_ROWS) */
#define BAR0 6                  /* first bar row: the middle's caret rows 1-3 */
#define AX 27                   /* the axis: its line, then ticks in rows 28 (all) and 29 (major) */
#define BARH (AX - BAR0)
/* Waterfall: 21 time rows, 63 bins with four 2-bit intensity values per
   byte (16 bytes per sweep). Separate from the output LCD bitmap; keeps
   current bargraph behavior fully unchanged until the user presses 2. */
#define WF_ROWS BARH
#define WF_STRIDE 16
#define WF_BYTES (WF_ROWS * WF_STRIDE)
#define SETTLE_US 3000          /* a sweep read after its tune (Aura's spectrum, wide) */
#define CHECK_US 12000          /* a settled read */
#define CHK_MS 70               /* sweeping: a check of the bar's channel this often */
#define SUB_HZ 20000u           /* a wide bin: one quick read this far apart across it */
#define SQ_DB FLUX_SURF_PEAK_SETTLED_DB /* settled dB above the floor */
#define HYST_DB 3
#define HANG_MS 1500
#define PARK_US 20000           /* a parked read every ~20 ms */
#define REFRESH_MS 5000
#define SFL_MS 30000            /* settled floor re-measured this often while sweeping */
#define FLUSH_MS 200            /* the screen (each flush ~20-40 ms) */
#define PEAK_DB FLUX_SURF_PEAK_MARGIN_DB /* shared peak margin */
#define DECAY_DB 3
#define MSG_MS 1500
#define NK 24                   /* known repeaters (the explorer's table) kept at a time */
#define NPM 128                 /* remembered peaks (8 B each, in the module store's free RAM) */
#define HMAX FLUX_SURF_PEAK_MAX_HEIGHT /* 1/8 px caret height */
#define PUSH FLUX_SURF_PEAK_PUSH /* 8 px per confirmed revisit */
#define NCONF FLUX_SURF_PEAK_CONFIRM_LIMIT /* settled checks per sweep */
#define NBAD 6                  /* an unconfirmed peak is read again after this many sweeps hear it */

#define GPIOB 0x48000400u
#define GPIOC 0x48000800u
#define GPIOF 0x48001400u
#define IDR 0x10u
#define ODR 0x14u
#define BSRR 0x18u
#define BRR 0x28u
#define ROWS_B ((1u << 0) | (1u << 4) | (1u << 9) | (1u << 10) | (1u << 11))


static uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }

typedef struct {
  uint32_t lo, hi, home;        /* the band's edges, and where BAND and 5 put the middle */
  uint8_t st, si, am;           /* default channel step (STEPS index), span (SPANS index), AM */
  char name[7];
} band_t;                       /* 24 */

/* the channel steps # goes through (Hz); 8.33 kHz is airband's 25/3 */
static const uint32_t STEPS[] = {
    1000u,
    5000u,
    6250u,
    8333u,
    10000u,
    12500u,
    20000u,
    25000u,
    50000u,
    100000u};
#define NSTEPS 10
#define ST_10K 4
#define ST_12K5 5
#define ST_25K 7

/* airband is receive only (the K6 never transmits there) and sits below its 136-174 MHz filter.
   Home is the band's centre, but MAR/WX's: NOAA weather's 162.475 (Jeff 2026-11-12: its centre,
   159.275 at +-1 MHz, showed neither the weather channels nor most of marine) */
static const band_t BANDS[] = {
    {144000000u, 148000000u, 146000000u, ST_10K, 2, 0, "2m"},
    {222000000u, 225000000u, 223500000u, ST_10K, 2, 0, "1.25m"},
    {430000000u, 450000000u, 440000000u, ST_25K, 3, 0, "70cm"},
    {462550000u, 467725000u, 465137500u, ST_12K5, 4, 0, "GMRS"},
    {156000000u, 162550000u, 162475000u, ST_25K, 3, 0, "MAR/WX"},
    {118000000u, 137000000u, 127500000u, ST_25K, 3, 1, "AIR"}};
#define NBANDS 6
/* fixed receiver gains (REG_13: LNA short [9:8], LNA [7:5], mixer [4:3], PGA [2:0]) from the
   most down, about 0, -7, -12, -17, -22, -27, -33 and -45 dB by egzumer's table of the steps;
   -7 is Aura's own top AGC entry */
static const int8_t GAIN_DB[] = {
    0,
    -7,
    -12,
    -17,
    -22,
    -27,
    -33,
    -45};
#define NGAINS 8
/* the span: the last bin's offset from the middle, x 2.5 kHz (100 kHz to 5 MHz) */
static const uint16_t SPANS[] = {40, 100, 200, 400, 1000, 2000};
#define NSPANS 6
/* Lens geometry is the original K6 policy extracted into Flux common code. */
/* the axis's ticks, kHz from the middle, as on log paper; 20 (the lens's edge), 100 and 1000 major */
static const uint16_t TICKS[] = {5,   10,  15,  20,  30,  40,  50,  60,  70,   80,   90,   100,  200,
                                 300, 400, 500, 600, 700, 800, 900, 1000, 2000, 3000, 4000, 5000};

/* Aura's KEY_TABLE: phase 0 (no row driven) side keys, then rows PB0, PB4, PB10, PB11, PB9;
   A/B = side 1/2, U/D up/down, M menu, X exit, N band, V vm, W a/b */
static const char KEYS[24] = {0,   'A', 0,   'B', '7', '8', '#', '9', '4', '5', '0', '6',
                              '1', '2', '*', '3', 'M', 'U', 'X', 'D', 'V', 'W', 0,   'N'};
static const uint8_t ROWPIN[6] = {0xFF, 0, 4, 10, 11, 9};
/* a caret's fall, ms per 1/8 px (A/B cycles it): the whole height in about 15 s, 1, 5, 20 min */
static const uint16_t FALL_MS[] = {100, 400, 2000, 8000};
static const char FALL[4][4] = {"15s", "1m", "5m", "20m"};
#define NFALL 4
#define NMD 3
static const char MD_NAME[NMD][4] = {"FM", "DSB", "AM"};
/* the title's own glyphs (API level 9; Jeff 2026-11-12 picked them from mock-ups): 0x80 a surfer
   (in cell 0, from the screen's edge), 0x81 a speaker for MON, 0x82 a pause for HLD. Six columns
   each, from a pixel left of the character's cell; bit r is the title bar's row 1 + r */
static const uint16_t GLYPHS[3 * 6] = {
    0x108, 0x1C4, 0x0A4, 0x09F, 0x0E7, 0x048,
    0x038, 0x038, 0x07C, 0x1FF, 0x000, 0x0BA,
    0x000, 0x0FE, 0x0FE, 0x000, 0x0FE, 0x0FE};
/* a remembered peak: where (the loudest read's frequency), how wide the bin that heard it was
   (a coarse outer bin only says roughly where), its caret's height (0: free) and whether a
   settled read confirmed it (a quick-read noise bump stays BAD, unhoppable, until it falls) */
typedef flux_surf_peak_t pm_t;

typedef struct {
  const k6_api_t *api;
  const band_t *bd;             /* the band */
  uint8_t *bmp;
  uint32_t ch, cen, now;         /* channel step, the middle (listening) frequency */
  uint32_t t_flush, t_open, t_full, t_sfl, t_msg, t_key, t_rep, t_auto, t_chk, t_w;
  int next, sweeps, npm;
  int sfl, sel_dbm;
  uint8_t si, qfl, parked, tuned, check, mon, hold, audio, hush, key, raw, full, refine, stale;
  uint8_t st, gx;               /* the channel step (STEPS index); fixed gain index, 0 auto */
  uint8_t qk, k1, w_down, w_fired; /* key caught mid-sweep; A/B long-press tracking */
  uint8_t w_preview, w_prev_fall; /* immediate A/B fall-rate preview, reversed on confirmed long tune */
  uint8_t sc;                   /* surfkeys: the script's next key */
  uint8_t fall;                 /* FALL_MS index */
  uint8_t md, zif;              /* key 4: the demodulator (FLUX_RF_FM, FLUX_RF_DSB, FLUX_RF_AM); REG_3D written */
#ifdef K6_SCAN_DSP_HOST
  km_surf_zoom_fn iq_hook;
  uint8_t wf_view, wf_next, wf_count;
#endif
  uint32_t t_fall;              /* the carets' fall: worked up to here */
  uint32_t rw;                  /* a jump's refine: how far (Hz) from the middle it may look */
  pm_t *pm;                     /* the remembered peaks (npm of them; none with no room) */
  flux_rf_audio_t af;            /* target audio route */
  uint16_t off[C + 1];          /* bin C+-k's offset from the middle, x L_HZ */
  uint32_t pk[NB];              /* where in its range a bin's loudest read was */
  flux_rf_saved_t saved;         /* target-owned receiver snapshot */
  uint8_t lvl[NB];              /* bars: quick reads, dBm + 174, 0 unknown */
  uint32_t heard[2];            /* bins whose last read held their bar up (not a bar falling) */
  uint8_t cf[NB];               /* this sweep: a bin's settled read right after its quick read rose
                                   to a peak, dBm + 174 (0 none) */
  uint8_t ncf;                  /* such reads left this sweep */
  char ln[40];
  char msg[22];                 /* line 5 for MSG_MS after a key: "no peak", "gain -12 dB" */
  uint32_t khz[NK];             /* the repeater table's valid entries: rx_hz, and their slots */
  uint16_t kslot[NK];
  int nk;
  /* (work space: the state lives in the module store's free RAM, not on the stack) */
  int16_t old[NV];              /* recentre: peak offset from cen, in 500 Hz units */
  uint8_t tmp[NB];              /* floor_q's sort, draw's carets */
  uint8_t bm[16 * ROWS];        /* the bitmap (KM_WF_ROWS rows) */
#ifdef K6_SCAN_DSP_HOST
  uint8_t wf[WF_BYTES];         /* 2-bit completed-sweep history */
#endif
} sf_t;

static uint32_t udiv(uint32_t n, uint32_t d) {
  uint32_t q = 0, bit = 1;
  while (d < n && !(d & 0x80000000u)) d <<= 1, bit <<= 1;
  while (bit) {
    if (n >= d) n -= d, q |= bit;
    d >>= 1, bit >>= 1;
  }
  return q;
}

static char *put(char *p, const char *s) {
  while (*s) *p++ = *s++;
  return p;
}

/* v in decimal, a '.' before its last dot digits */
static char *fix(char *p, uint32_t v, int dot) {
  char t[11];
  int n = 0;
  do {
    uint32_t q = udiv(v, 10);
    t[n++] = (char)('0' + v - 10 * q);
    v = q;
  } while (v || n <= dot);
  while (n) {
    if (dot && n == dot) *p++ = '.';
    *p++ = t[--n];
  }
  return p;
}

static char *sint(char *p, int v) {
  if (v < 0) *p++ = '-', v = -v;
  return fix(p, (uint32_t)v, 0);
}

static char *mhz(char *p, uint32_t hz, int dec) { return fix(p, udiv(hz, dec == 5 ? 10 : dec == 4 ? 100 : 1000), dec); }

/* the listening frequency's decimals: 4, or 5 off the 100 Hz raster (6.25 and 8.33 kHz steps) */
static int cdec(sf_t *s) { return s->cen - 100 * udiv(s->cen, 100) ? 5 : 4; }

/* a step in kHz: "6.25k", "12.5k", "25k" */
static char *stepn(char *p, uint32_t step) {
  p = fix(p, udiv(step, 10), 2);
  while (p[-1] == '0') p--;
  if (p[-1] == '.') p--;
  *p++ = 'k';
  return p;
}

/* a span: "100k", "2.5M" */
static char *spanx(char *p, uint32_t hz) {
  if (hz < 1000000u) return stepn(p, hz);
  p = fix(p, udiv(hz, 100000), 1);
  if (p[-1] == '0') p -= 2;
  *p++ = 'M';
  return p;
}

static void say_end(sf_t *s, char *p) {
  *p = 0;
  s->api->say(s->ln);
}

static int dbm(sf_t *s) { return flux_rf_rssi_dbm(s->api); }

/* with the audio open: speaker off (1) while the receiver tunes about, back on (0) once it has
   settled on the listening frequency again; a retune with the amp on buzzes (Jeff, 2026-11-10) */
static void hush(sf_t *s, int on) {
  if (!s->audio || on == s->hush) return;
  s->hush = (uint8_t)on;
  flux_rf_audio_route(s->api, s->af, !on);
}

static void kp_peek(sf_t *s);
static uint32_t bin_hz(sf_t *s, int i);

/* the level at hz in dBm, us after its tune (the wide filter); a look at the keys too, so a
   press during a whole sweep (up to ~0.5 s at the wide spans) isn't lost */
static int read_hz(sf_t *s, uint32_t hz, uint32_t us) {
  hush(s, 1);
  flux_rf_tune_rx(s->api, hz, FLUX_RF_WIDE);
  flux_rf_wait_us(s->api, us);
  kp_peek(s);
  return dbm(s);
}

static int read_at(sf_t *s, int i, uint32_t us) { return read_hz(s, bin_hz(s, i), us); }

static void audio(sf_t *s, int on) {
  if (on == s->audio && !s->hush) return;
  s->audio = (uint8_t)on;
  s->hush = 0;
  flux_rf_audio_route(s->api, s->af, on);
}

/* the demodulator (the band's, or key 4's): AM (REG_47 AF 7) with the AFC off, as Aura's
   apply_modulation; DSB (AF 5 at the zero IF, REG_3D 0, the AFC off: the firmwares' "USB",
   docs/k6-afsweep.md); else FM with REG_73 as Aura had it. Aura's AM AGC (REG_14 0, REG_49
   (50 << 7) | 32) is left out: with it the RSSI never rose on the IC-7100's AM carrier
   (docs/k6-if-modem.md, 2026-11-06), and the bars and the squelch are all RSSI. REG_3D is
   written only once DSB has been used (the tuning keeps it: docs/k6-acars.md, seventh run) */
static void demod(sf_t *s) {
  flux_rf_demod(s->api, &s->saved, (flux_rf_mode_t)s->md,
                &s->zif, &s->af, s->audio && !s->hush);
}

/* monitor: the chip's own squelch open all the way (on), or put back as Aura had it. Jeff heard
   MON cut weak signals (2026-11-11) though the module never closes the audio there: the chip
   (or Aura under it) still follows its squelch result, REG_0C bit 1 */
static void squelch(sf_t *s, int on) {
  flux_rf_monitor(s->api, &s->saved, on);
}

/* the receiver's gain: Aura's AGC (gx 0), or fixed at the selected gain (REG_7E bit 15, index 3
   = REG_13); the RSSI moves with it, so the settled floor is measured again */
static void gain(sf_t *s) {
  char *p = put(s->msg, "gain ");
  if (s->gx) {
    flux_rf_gain(s->api, &s->saved, s->gx);
    p = put(sint(p, GAIN_DB[s->gx - 1]), " dB");
  } else {
    flux_rf_gain(s->api, &s->saved, 0);
    p = put(p, "auto");
  }
  *p = 0;
  s->t_msg = s->now + MSG_MS;
}

static void note(sf_t *s, const char *t) {
  put(s->msg, t)[0] = 0;
  s->t_msg = s->now + MSG_MS;
}

/* ---- the keypad ---- */

static int kp_scan(sf_t *s) {
  int ph, k = 0;
  for (ph = 0; ph < 6 && !k; ph++) {
    uint32_t c, col;
    wr(GPIOB + BSRR, ROWS_B);
    if (ph) wr(GPIOB + BRR, 1u << ROWPIN[ph]);
    s->api->delay_us(5);
    c = rd(GPIOC + IDR);
    if (!(c & (1u << 13))) col = 0;
    else if (!(c & (1u << 14))) col = 1;
    else if (!(rd(GPIOF + IDR) & (1u << 6))) col = 2;
    else if (!(rd(GPIOB + IDR) & (1u << 14))) col = 3;
    else continue;
    k = KEYS[4 * ph + col];
  }
  wr(GPIOB + BSRR, ROWS_B);
#ifdef K6_SCAN_DSP_HOST
  if(!k && s->api->level>=34 && s->api->scan_key) k=s->api->scan_key();
#endif
  return k;
}

#define SURF_AB_HOLD_MS 600u

/* A/B keeps its old short action. A held press becomes the VFO-B tune event, including when
   the keypad is being sampled inside the sweep instead of the outer event loop. */
static int kp_ab_update(sf_t *s, int stable, uint32_t now) {
  if (stable == 'W') {
    if (!s->w_down) {
      s->w_down = 1;
      s->w_fired = 0;
      s->t_w = now;
      /* React at the *press*, not its release: a 100-ms tap must
         update the fall-rate note within 100 ms, even during RX sweeps. */
      return 'W';
    } else if (!s->w_fired && (uint32_t)(now - s->t_w) >= SURF_AB_HOLD_MS) {
      s->w_fired = 1;
      return 'w';
    }
  } else if (s->w_down) {
    s->w_down = s->w_fired = 0;
    s->w_preview = 0;
    /* Already delivered W at the debounced press. The next press must
       keep its own old fall rate for possible long-press rollback. */
  }
  return 0;
}

/* between reads: a new key read the same twice in a row is kept for the main loop (once), and a
   release read twice lets the same key count again */
static void kp_peek(sf_t *s) {
  int k = kp_scan(s);
  if (k == s->k1) {
    if (!k) {
      int ev = kp_ab_update(s, 0, s->api->ms());
      if (ev && !s->qk) s->qk = (uint8_t)ev;
      s->key = 0;
    } else if (k != s->key && !s->qk) {
      if (k == 'W') {
        int ev = kp_ab_update(s, k, s->api->ms());
        if (ev && !s->qk) s->qk = (uint8_t)ev;
        s->key = (uint8_t)k;
      } else {
        s->qk = s->key = (uint8_t)k;
        s->t_rep = s->now + 400;
#ifdef K6_SCAN_DSP_HOST
        if(k=='U'||k=='D')s->t_auto=s->now;
#endif
      }
    } else if (k == 'W') {
      int ev = kp_ab_update(s, k, s->api->ms());
      if (ev && !s->qk) s->qk = (uint8_t)ev;
    }
  }
  s->k1 = (uint8_t)k;
}

/* a key event: the key once it reads the same twice 10 ms apart; UP and DOWN repeat */
static int kp_event(sf_t *s) {
  int k;
  if (s->now - s->t_key < 10) return 0;
  s->t_key = s->now;
  k = kp_scan(s);
  if (k != s->raw) {
    s->raw = (uint8_t)k;
    return 0;
  }
  if (k != s->key) {
    s->key = (uint8_t)k;
    s->t_rep = s->now + 400;
#ifdef K6_SCAN_DSP_HOST
    if(k=='U'||k=='D')s->t_auto=s->now;
#endif
    if (k == 'W' || s->w_down) return kp_ab_update(s, k, s->now);
    return k;
  }
  if (k == 'W') return kp_ab_update(s, k, s->now);
  if ((k == 'U' || k == 'D') && (int32_t)(s->now - s->t_rep) >= 0) {
#ifdef K6_SCAN_DSP_HOST
    s->t_rep = s->now + km_surf_nav_period(s->now-s->t_auto);
#else
    s->t_rep = s->now + 120;
#endif
    return k;
  }
  return 0;
}

/* ---- the scale ---- */

/* the offsets for the span: a smooth geometric curve out from the middle (LK, LG), each step at
   least one unit */
static void lens(sf_t *s) {
  FLUX_SURF_LENS_OFFSETS_VALID(s->off, s->si);
}

/* bin i's distance from the middle, in bins */
static int dist(int i) { return i < C ? C - i : i - C; }

/* A bin's current frequency is determined by the centre, lens and band. */
static uint32_t bin_hz(sf_t *s, int i) {
  return flux_surf_lens_frequency_valid(s->cen, s->off, (unsigned)i,
                                        s->bd->lo, s->bd->hi);
}

/* the step around bin i, x L_HZ */
static uint32_t spu(sf_t *s, int i) {
  int a = dist(i);
  return a < C ? s->off[a + 1] - s->off[a] : s->off[C] - s->off[C - 1];
}

/* the step around bin i (Hz) */
static uint32_t sp(sf_t *s, int i) { return L_HZ * spu(s, i); }

/* the frequencies bin i stands for: halfway to its neighbours */
static void cov(sf_t *s, int i, uint32_t *lo, uint32_t *hi) {
  int a = dist(i);
  uint32_t out = sp(s, i) / 2, in = a ? L_HZ * (s->off[a] - s->off[a - 1]) / 2 : out;
  uint32_t hz = bin_hz(s, i);
  *lo = hz - (i < C ? out : in);
  *hi = hz + (i < C ? in : out);
}

/* the bin nearest f, if f is within half its step of it; -1 if none */
static int bin_of(sf_t *s, uint32_t f) {
  int i, b = -1;
  uint32_t d, bd = ~0u;
  for (i = 0; i < NV; i++) {
    uint32_t hz = bin_hz(s, i);
    if (hz) {
      d = hz > f ? hz - f : f - hz;
      if (d < bd) bd = d, b = i;
    }
  }
  return b >= 0 && 2 * bd <= sp(s, b) ? b : -1;
}

/* settled floor: the second lowest of 8 bins' settled reads */
static void measure_sfl(sf_t *s) {
  int j, a = 999, b = 999;
  for (j = 3; j < NV; j += 8) {
    int d;
    if (!bin_hz(s, j)) continue;
    d = read_at(s, j, CHECK_US);
    if (d < a) b = a, a = d;
    else if (d < b) b = d;
  }
  if (a == 999) a = read_at(s, C, CHECK_US);   /* (a band edge: the middle is always in it) */
  s->sfl = b < 999 ? b : a;
  s->t_sfl = s->api->ms();
  s->tuned = 0;
}

/* after the bar moves: listen there afresh (monitor: just retune) */
static void moved(sf_t *s) {
  s->tuned = 0;
  if (!s->mon) {
    audio(s, 0);
    s->parked = 0;
    s->check = 1;
  }
}

/* the middle on hz (in the band, on its channel raster) and the scale around it; each bin keeps
   the loudest old bin whose loudest read falls in its range */
static void recentre(sf_t *s, uint32_t hz) {
  const band_t *b = s->bd;
  uint32_t lo, hi;
  int i, j;
  if (hz < b->lo) hz = b->lo;
  if (hz > b->hi) hz = b->hi;
  {
#ifdef K6_SCAN_DSP_HOST
    uint32_t previous = s->cen;
#endif
    s->cen = b->lo + udiv(hz - b->lo + s->ch / 2, s->ch) * s->ch;
    if (s->cen > b->hi) s->cen -= s->ch;
#ifdef K6_SCAN_DSP_HOST
    if (s->cen != previous) s->wf_count = s->wf_next = 0;
#endif
  }
  for (i = 0; i < NV; i++) {
    uint32_t o = L_HZ * s->off[dist(i)], f = i < C ? s->cen - o : s->cen + o;
    {
      int32_t delta = (int32_t)s->pk[i] - (int32_t)s->cen;
      s->old[i] = (int16_t)(delta < 0 ? -(int32_t)udiv((uint32_t)-delta, L_HZ)
                                      : (int32_t)udiv((uint32_t)delta, L_HZ));
    }
    s->cf[i] = s->lvl[i];         /* reuse this per-bin scratch until the remap is complete */
    s->pk[i] = f >= b->lo && f <= b->hi ? f : 0;
    s->lvl[i] = 0;
  }
  s->stale = 1;
  for (i = 0; i < NV; i++) {
    if (!bin_hz(s, i)) continue;
    cov(s, i, &lo, &hi);
    for (j = 0; j < NV; j++)
      {
        int32_t old_hz = (int32_t)s->cen + (int32_t)L_HZ * s->old[j];
        if (s->cf[j] > s->lvl[i] && old_hz >= (int32_t)lo && old_hz < (int32_t)hi)
          s->lvl[i] = s->cf[j], s->pk[i] = (uint32_t)old_hz;
      }
  }
  for (i = 0; i < NV; i++) s->cf[i] = 0;
}

/* a fresh scale on hz at the span SPANS[si] */
static void window(sf_t *s, uint32_t hz) {
  int i;
#ifdef K6_SCAN_DSP_HOST
  s->wf_count = s->wf_next = 0; /* band/scale identity changed */
#endif
  s->ch = STEPS[s->st];
  lens(s);
  for (i = 0; i < NB; i++) s->lvl[i] = 0;
  recentre(s, hz);
  s->t_chk = s->api->ms();
  s->next = 0;
  s->full = 0;
  s->refine = 0;
  measure_sfl(s);
  s->t_sfl = s->t_sfl - SFL_MS;        /* and again after the first sweep: reads right after a
                                         new band's big retune may not have settled (Jeff,
                                         2026-11-12: no carets after BAND until UP / DOWN) */
  moved(s);
}

static int is_peak(sf_t *s, int i) {
  return flux_surf_is_peak(s->lvl, NV, (unsigned)i, s->qfl);
}

/* "sel <bar MHz> <its settled dBm> <the settled floor>" */
static void say_sel(sf_t *s) {
  char *p = put(s->ln, "sel ");
  p = mhz(p, s->cen, cdec(s));
  *p++ = ' ';
  p = sint(p, s->sel_dbm);
  *p++ = ' ';
  say_end(s, sint(p, s->sfl));
}

/* ---- remembered peaks (Jeff, 2026-11-11): a caret over each peak heard lately ---- */

/* f on the band's channel raster */
static uint32_t raster(sf_t *s, uint32_t f) {
  uint32_t lo = s->bd->lo;
  return lo + udiv(f - lo + s->ch / 2, s->ch) * s->ch;
}

static uint32_t peak_raster(void *ctx, uint32_t hz) {
  return raster((sf_t *)ctx, hz);
}

/* after a sweep: each peak lifts the caret of the remembered peak it is (the nearest within half
   the wider bin of the two, or a channel), or takes a free entry (else the lowest caret's) once
   a settled read confirms it (SQ_DB over the settled floor; bench run 1 on 2026-11-08 stopped
   on -103 to -122 dBm quick-read bumps without it), NCONF a sweep at most; a peak that fails
   is kept BAD so it isn't read again until its caret falls */
static void pm_push(sf_t *s) {
  int i, k, c, conf = NCONF;
  for (i = 0; i < NV; i++) {
    uint32_t f, w;
    unsigned a, z;
    if (!is_peak(s, i) || !(s->heard[i >> 5] & (1u << (i & 31)))) continue;
    flux_surf_peak_plateau(s->lvl,NV,(unsigned)i,C,KI,&a,&z);
    f = (s->pk[a] + s->pk[z]) >> 1;
    for (c = 0, k = (int)a; k <= (int)z; k++)
      if (s->cf[k] > c) c = s->cf[k];
    /* A coarse bin's true strongest read is no more precise than the
       20-kHz sub-sampling distance. K6's channel may be narrower. */
    w = spu(s, i);
    if (w > SUB_HZ / L_HZ) w = SUB_HZ / L_HZ;
    /* Two confirmed wide-FM response lobes can straddle one channel.
       Merge only *resolved* bins, and only on that same channel raster.
       Coarse (20-kHz-subread) records retain their actual read position. */
    if (sp(s, i) <= SUB_HZ)
      f = flux_surf_peak_align_raster(s->pm, (unsigned)s->npm,
                                     f, s->ch, peak_raster, s);
    flux_surf_offer_t p = flux_surf_peak_offer(s->pm, (unsigned)s->npm,
        f, (uint16_t)w, s->ch, (uint8_t)c, s->sfl, NBAD,
        conf && !s->qk);
    if (p.needs_read) {
      conf--;
      /* Physical receive/settle stays here, outside the shared policy.
         A later async adapter can honor this request nonblockingly. */
      int d = read_hz(s, f, CHECK_US);
      s->tuned = 0;
      flux_surf_peak_finish(s->pm, (unsigned)s->npm, p.slot,
                            f, (uint16_t)w, d, s->sfl, NBAD);
    }
  }
}

/* the bar's channel read settled SQ_DB over the floor (the squelch opened on it, or a parked
   read): that is a confirm. Its caret (or a new one) is good and at least PUSH high. A single
   confirm read after a sweep can land between overs and leave a station that plays on the bar
   with no caret (Jeff, 2026-11-11: 464.500 sounded fine and its bar stood tall) */
static void pm_heard(sf_t *s) {
  flux_surf_peak_heard(s->pm, (unsigned)s->npm, s->cen, s->ch,
                       (uint16_t)udiv(s->ch, L_HZ));
}

/* 1 if a confirmed caret already covers f (no settled read needed for it) */
static int pm_good(sf_t *s, uint32_t f) {
  return flux_surf_peak_good(s->pm, (unsigned)s->npm, f, s->ch);
}

/* the carets fall one 1/8 px every FALL_MS (time, not sweeps: a sweep takes 0.1 to 2.5 s); not
   while the scan is paused (hold on a station that plays, or monitor: no sweeps), and on from
   where they were after it (Jeff, 2026-11-13) */
static void pm_fall(sf_t *s) {
  uint32_t n = udiv(s->now - s->t_fall, FALL_MS[s->fall]);
  if (s->parked && (s->hold || s->mon)) n = 0, s->t_fall = s->now;
  if (!n) return;
  s->t_fall += n * FALL_MS[s->fall];
  if (n > 255) n = 255;
  flux_surf_peak_decay(s->pm, (unsigned)s->npm, n);
}

/* a side key: the middle to the nearest remembered peak (caret still up, confirmed, on another
   channel) going d, whether or not it is on the air now: no search, the sweeps go on as they
   were; a caret only a coarse bin heard is refined after the next read of the lens (refine_lens). None that way: "no peak" and the middle stays (the bench build wraps) */
static void jump(sf_t *s, int d) {
  unsigned slot;
  uint32_t selected;
  if (!flux_surf_peak_select(s->pm, (unsigned)s->npm, s->cen,
                              s->bd->lo, s->bd->hi, peak_raster, s,
                              d, &slot, &selected)) {
    note(s, "no peak");
#ifdef SURF_AUTO_S
    window(s, s->bd->lo);
#endif
    return;
  }
  pm_t *b = &s->pm[slot];
  recentre(s, b->f);
  b->f = s->cen;
  s->refine = L_HZ * b->w > s->ch;
  s->rw = L_HZ * b->w / 2 > s->ch ? L_HZ * b->w / 2 : s->ch;
  if (s->refine) b->w = (uint16_t)udiv(s->ch, L_HZ);
  moved(s);
#ifdef SURF_AUTO_S
  s->sel_dbm = read_at(s, C, CHECK_US);
  s->tuned = 0;
  say_sel(s);
#endif
}

/* the middle to f (in the band) and listen there */
static void go_to(sf_t *s, uint32_t f) {
  if (f < s->bd->lo || f > s->bd->hi) return;
  recentre(s, f);
  moved(s);
}

/* a new band: its default step and span, AM or FM, the middle on its centre */
static void band(sf_t *s, const band_t *b) {
  int k;
  for (k = 0; k < s->npm; k++) s->pm[k].h = 0;   /* (the remembered peaks are the band's) */
  s->bd = b;
  s->st = b->st;
  s->si = b->si;
  s->md = b->am ? FLUX_RF_AM : FLUX_RF_FM;
  demod(s);
  window(s, b->home);
}

#ifdef K6_SCAN_DSP_HOST
/* Use the module-owned close-in view without discarding SURF's peak/repeater
 * state. On return, re-centre the normal logarithmic sweep on the new VFO. */
static void surf_close_iq(sf_t *s, unsigned zoom, uint32_t timeout_ms){
  km_surf_zoom_t c;
  c.hz=s->cen;c.step=s->ch;c.lo=s->bd->lo;c.hi=s->bd->hi;c.home=s->bd->home;
  c.timeout_ms=timeout_ms;c.zoom=zoom;
  c.repeaters=s->khz;c.nrepeaters=(uint32_t)s->nk;
  c.peaks=s->pm;c.npeaks=(uint32_t)s->npm;
  int ev=s->iq_hook(s->api,&c);
  s->wf_count=s->wf_next=0;
  go_to(s,c.hz);
  s->stale=1;
  if(ev=='X')s->qk='X';
  else if(ev=='A')jump(s,1);
  else if(ev=='B')jump(s,-1);
  else if(ev=='N')band(s,s->bd+1==BANDS+NBANDS?BANDS:s->bd+1);
  else if(ev=='#'||ev=='4'||ev=='7'||ev=='8'||ev=='9'||ev=='*'||ev=='0'||ev=='W')s->qk=(uint8_t)ev;
  else if(ev<0)note(s,"IQ unavailable");
}
#endif

static void on_key(sf_t *s, int k) {
  switch (k) {
#ifdef K6_SCAN_DSP_HOST
  case 'U': go_to(s,s->cen+s->ch*km_surf_nav_step(s->now-s->t_auto));break;
  case 'D': go_to(s,s->cen-s->ch*km_surf_nav_step(s->now-s->t_auto));break;
#else
  case 'U': go_to(s, s->cen + s->ch); break;
  case 'D': go_to(s, s->cen - s->ch); break;
#endif
  case '5':
    go_to(s, s->bd->home);
    break;
  case 'A': jump(s, 1); break;
  case 'B': jump(s, -1); break;
#ifdef K6_SCAN_DSP_HOST
  case '2':                           /* alternate bargraph and completed-sweep waterfall */
    s->wf_view ^= 1;
    note(s, s->wf_view ? "waterfall" : "bars");
    break;
#endif
  case 'W':                           /* Debounced A/B press: early fall-rate preview */
    if (s->w_down && !s->w_preview) {
      s->w_prev_fall = s->fall;
      s->w_preview = 1;
    }
    s->fall = (uint8_t)(s->fall + 1 == NFALL ? 0 : s->fall + 1);
    put(put(s->msg, "fall "), FALL[s->fall])[0] = 0;
    s->t_msg = s->now + MSG_MS;
    break;
  case 'N': band(s, s->bd + 1 == BANDS + NBANDS ? BANDS : s->bd + 1); break;
  case '#':                           /* the next channel step (a new band resets it) */
    s->st = (uint8_t)(s->st + 1 == NSTEPS ? 0 : s->st + 1);
    s->ch = STEPS[s->st];             /* (the middle stays; UP / DOWN go onto the new raster) */
    note(s, "step");
    stepn(s->msg + 5, s->ch)[0] = 0;
    s->msg[4] = ' ';
    break;
  case '7':                           /* fixed gain down (from auto: 6 dB under the top) */
  case '9':                           /* fixed gain up (from auto: the top) */
    if (!s->gx) s->gx = k == '7' ? 2 : 1;
    else if (k == '7' ? s->gx < NGAINS : s->gx > 1) s->gx = (uint8_t)(s->gx + (k == '7' ? 1 : -1));
    gain(s);
    measure_sfl(s);
    s->stale = 1;
    moved(s);
    break;
  case '8':                           /* the receiver's own AGC again */
    s->gx = 0;
    gain(s);
    measure_sfl(s);
    s->stale = 1;
    moved(s);
    break;
  case '1':
#ifdef K6_SCAN_DSP_HOST
    if(s->si==0 && s->iq_hook){surf_close_iq(s,1,0);break;}
#endif
  case '3':
    if (k == '1' ? s->si == 0 : s->si == NSPANS - 1) break;
    s->si = (uint8_t)(s->si + (k == '1' ? -1 : 1));
#ifdef K6_SCAN_DSP_HOST
    s->wf_count = s->wf_next = 0;
#endif
    lens(s);
    recentre(s, s->cen);
    break;
  case '*':
    s->mon ^= 1;
    squelch(s, s->mon);
    s->tuned = 0;
    s->parked = s->mon;               /* (monitor: park_step opens the audio once tuned) */
    if (!s->mon) moved(s);
    break;
  case '0':
    s->hold ^= 1;
    break;
  case '4':                           /* the demodulator: FM, DSB, AM, FM (a new band resets it) */
    s->md = (uint8_t)(s->md + 1 == NMD ? 0 : s->md + 1);
    demod(s);
    note(s, MD_NAME[s->md]);
    measure_sfl(s);                   /* (the zero IF's floor is another) */
    s->stale = 1;
    moved(s);
    break;
  case 'M': say_sel(s); break;
  }
}

/* ---- sweeping ---- */

/* a quick read r (dBm) at f, where the bin had o, rose to a new peak with no confirmed caret: a
   settled read is due here and now (one of NCONF a sweep): wait for it, 1. One after the sweep
   (0.1-2.5 s later) missed a station that pulses, and its caret never came (Jeff, 2026-11-12:
   a peak at +20 kHz). After a move a bin's level is lent from the old scale: any rise counts */
static int conf_now(sf_t *s, int r, int o, uint32_t f) {
  if (!flux_surf_peak_confirm_rise(r, o, s->qfl,
                                   s->full, s->ncf, s->stale,
                                   pm_good(s, f))) return 0;
  s->ncf--;
  flux_rf_wait_us(s->api, CHECK_US - SETTLE_US);
  return 1;
}

/* bin i's quick level: the loudest of reads SUB_HZ apart across its range (the wide filter's
   width: a coarse bin far out would miss a carrier between two bins), and where it was */
static void sweep_bin(sf_t *s, int i) {
  uint32_t lo, hi, f, at = bin_hz(s, i);
  int r, o = s->lvl[i], v;
  cov(s, i, &lo, &hi);
  s->cf[i] = 0;
  flux_surf_sample_plan_t plan =
      flux_surf_sample_plan(lo, hi, at, SUB_HZ);
  if (!plan.step_hz) {                    /* lens and <=20-kHz bins: one read */
    r = read_at(s, i, SETTLE_US);
    /* A new peak's settled read happens before a pulsed station unkeys. */
    if (conf_now(s, r, o, at)) {
      v = dbm(s) + 174;
      s->cf[i] = (uint8_t)(v < 1 ? 1 : v);
    }
  } else {
    r = -999;
    for (f = flux_surf_sample_next(&plan); f && !s->qk;
         f = flux_surf_sample_next(&plan))
      if (f >= s->bd->lo && f <= s->bd->hi && (v = read_hz(s, f, SETTLE_US)) > r) {
        r = v, at = f;
        /* Rising-bin confirmation shares this read budget with narrow bins. */
        if (!s->cf[i] && conf_now(s, r, o, f)) {
          v = dbm(s) + 174;
          s->cf[i] = (uint8_t)(v < 1 ? 1 : v);
        }
      }
    if (s->qk) return;                     /* preserve K6 key cancellation */
    if (r == -999) r = read_at(s, i, SETTLE_US);
  }
  if (r + 174 >= o || !o || s->stale) s->pk[i] = at;
  r += 174;
  if (r < 1) r = 1;
  if (r + DECAY_DB > o) s->heard[i >> 5] |= 1u << (i & 31);
  else s->heard[i >> 5] &= ~(1u << (i & 31));
  /* (the first sweep after a move replaces the levels the old scale lent it) */
  s->lvl[i] = (uint8_t)(r >= o || !o || s->stale ? r : (o - r > DECAY_DB ? o - DECAY_DB : r));
}

/* the quartile of the scale's known bars */
static void floor_q(sf_t *s) {
  s->qfl = (uint8_t)flux_surf_floor_quartile(s->lvl, s->tmp, NV, s->qfl);
}

/* after a jump to a caret a coarse bin heard: the loudest bin of the lens within half that
   bin's width (or a channel), if that is another channel, is the station: the middle moves
   there once more; 1 if it moved */
static int refine_lens(sf_t *s) {
  unsigned a, z;
  s->refine = 0;
  if (!flux_surf_peak_refine_bins(s->lvl, s->off, NV, C, KI,
                                   s->cen, s->bd->lo, s->bd->hi, s->rw,
                                   &a, &z)) return 0;
  /* Preserve K6's strongest-*read* plateau center and channel raster. */
  uint32_t f = (s->pk[a] + s->pk[z]) >> 1;
  if (raster(s, f) == s->cen) return 0;
  recentre(s, f);
  moved(s);
  return 1;
}

/* One history row only after a complete sweep. Quantize from the measured
   quick-RSSI floor; neither sweep timing nor RF dBm is encoded in the row.
   Recentre/zoom/band always invalidates old frequency coordinates. */
#ifdef K6_SCAN_DSP_HOST
static void wf_push(sf_t *s) {
  uint8_t *row = s->wf + WF_STRIDE * s->wf_next;
  int i;
  for (i = 0; i < WF_STRIDE; i++) row[i] = 0;
  for (i = 0; i < NV; i++) {
    int v, delta, q;
    if (!bin_hz(s, i) || !(v = s->lvl[i]) || !s->qfl) continue;
    delta = v - s->qfl;
    q = delta < 4 ? 0 : delta < 9 ? 1 : delta < 16 ? 2 : 3;
    row[i >> 2] |= (uint8_t)(q << (6 - 2 * (i & 3)));
  }
  if (++s->wf_next == WF_ROWS) s->wf_next = 0;
  if (s->wf_count < WF_ROWS) s->wf_count++;
}

#endif
static void sweep_done(sf_t *s) {
  s->sweeps++;
  s->full = 1;
  s->stale = 0;
  floor_q(s);
#ifdef K6_SCAN_DSP_HOST
  wf_push(s);  /* completed snapshot, never a partial/aborted sweep */
#endif
  pm_push(s);
  s->ncf = NCONF;
  if (s->refine) refine_lens(s);
}

/* a settled read of the bar's channel: opens the audio on a signal */
static void check_bar(sf_t *s) {
  int d, i;
  s->check = 0;
  s->t_chk = s->api->ms();
  d = s->sel_dbm = read_at(s, C, CHECK_US);
  s->tuned = 1;
  if (d < s->sfl) s->sfl = d;
  /* a signal there, or a jump to refine (it may have landed a channel off its station): the lens
     first (17 single reads, ~0.1 s), for the refine and the station's shape. Parking, the rest
     keeps the levels the old scale lent it until the first refresh (a whole sweep here held the
     audio and the keys 1-2 s: Jeff, 2026-11-11); sweeping, the next sweep replaces them all */
  if (s->stale && (d >= s->sfl + SQ_DB || s->refine)) {
    for (i = C - KI; i <= C + KI && !s->qk; i++)
      if (bin_hz(s, i)) sweep_bin(s, i);
    if (s->qk) return;                  /* a key came: it goes first */
    if (s->refine && refine_lens(s)) return;   /* the middle moved again: check there */
    s->tuned = 0;
  }
  if (d >= s->sfl + SQ_DB) {
    s->stale = 0;
    s->parked = 1;
    s->t_open = s->t_full = s->api->ms();
    /* no whole sweep yet on this window (BAND, the start): one now, not 5 s on, so the band's
       other stations get their carets while this one plays (Jeff, 2026-11-12) */
    if (!s->full) s->t_full -= REFRESH_MS;
    audio(s, 1);
    pm_heard(s);
  }
}

static void sweep_step(sf_t *s) {
  if (bin_hz(s, s->next)) {
    sweep_bin(s, s->next);
    s->tuned = 0;
  }
  if (++s->next >= NV) {
    s->next = 0;
    sweep_done(s);
    if (s->now - s->t_sfl >= SFL_MS) measure_sfl(s);
  }
  if (s->api->ms() - s->t_chk >= CHK_MS) s->check = 1;
}

static void park_step(sf_t *s) {
  int d;
  if (!s->tuned) {
    d = read_at(s, C, CHECK_US);
    s->tuned = 1;
    hush(s, 0);
  } else {
    flux_rf_wait_us(s->api, PARK_US);
    d = dbm(s);
  }
  /* monitor: open here, not only on the retune above: a bar check due when '*' came (one every
     CHK_MS while sweeping) did the retune, and the speaker stayed shut (Jeff, 2026-11-13) */
  if (s->mon && !s->audio) audio(s, 1);
  s->sel_dbm = d;
  if (d >= s->sfl + SQ_DB) pm_heard(s);   /* (monitor too: what plays gets a caret) */
  if (d >= s->sfl + SQ_DB - HYST_DB) s->t_open = s->now;
  if (!s->mon && s->now - s->t_open > HANG_MS) {
    audio(s, 0);
    s->parked = 0;
    return;
  }
  if (!s->hold && (s->stale || (!s->mon && s->now - s->t_full >= REFRESH_MS))) {   /* (stale: a zoom) */
    int i;
    for (i = 0; i < NV && !s->qk; i++)   /* (read_hz hushes the speaker; the next read unhushes it) */
      if (bin_hz(s, i)) sweep_bin(s, i);
    if (!s->qk) sweep_done(s);          /* (a key cut it short: it goes first) */
    s->tuned = 0;
    s->t_full = s->api->ms();
  }
}

/* ---- the screen ---- */

static void px(uint8_t *b, int x, int r) {
  if ((unsigned)x < 128) b[16 * r + (x >> 3)] |= (uint8_t)(0x80 >> (x & 7));
}

static void xpx(uint8_t *b, int x, int r) {
  if ((unsigned)x < 128) b[16 * r + (x >> 3)] ^= (uint8_t)(0x80 >> (x & 7));
}

/* bin i's two pixels in row r */
static void pair(uint8_t *b, int i, int r) { b[16 * r + (i >> 2)] |= (uint8_t)(0xC0 >> (2 * (i & 3))); }

/* Draw newest completed sweep at the top, then older sweeps below it.
   1/2/3 use sparse/half/full pixel density to show relative intensity on
   the monochrome LCD. The upper markers and lower frequency ruler remain. */
#ifdef K6_SCAN_DSP_HOST
static void wf_paint(sf_t *s, uint8_t *b) {
  int age, i;
  for (age = 0; age < s->wf_count; age++) {
    int r = BAR0 + age;
    unsigned slot = s->wf_next + WF_ROWS - 1u - (unsigned)age;
    const uint8_t *row;
    if (slot >= WF_ROWS) slot -= WF_ROWS;
    row = s->wf + WF_STRIDE * slot;
    for (i = 0; i < NV; i++) {
      int q = (row[i >> 2] >> (6 - 2 * (i & 3))) & 3;
      if (q == 3) pair(b, i, r);
      else if (q == 2) px(b, 2 * i + ((i + age) & 1), r);
      else if (q == 1 && !((i + age) & 3)) px(b, 2 * i, r);
    }
  }
}

#endif
/* the explorer's repeater table (c/k6/rt.h, level 5's fl_read): every valid record's rx_hz and
   slot, read once at the start (1024 reads of 8 bytes, ~0.1 s) */
static void rt_load(sf_t *s) {
  uint8_t r[18];
  int i;
  for (i = 0; i < RT_SLOTS && s->nk < NK; i++) {
    s->api->fl_read(RT_BASE + 64u * (uint32_t)i, r, sizeof r); /* (in range: it can't refuse) */
    if (r[0] == 0xFC && r[1] && !(r[16] & (RT_F_VFO & 0xFF)) &&
        !(r[17] & (RT_F_VFO >> 8))) {
      s->khz[s->nk] = r[4] | (uint32_t)r[5] << 8 | (uint32_t)r[6] << 16 | (uint32_t)r[7] << 24;
      s->kslot[s->nk++] = (uint16_t)i;
    }
  }
}

/* line 5 on a known repeater: its call, offset (MHz) and TX tone, from its record */
static char *rt_info(sf_t *s, int slot) {
  uint8_t r[44];               /* record bytes 8..51 */
  char *p = s->ln;
  int32_t off;
  int i, tone;
  s->api->fl_read(RT_BASE + 64u * (uint32_t)slot + 8, r, 44);
  for (i = 32; i < 42 && r[i] > ' ' && r[i] < 0x7F; i++) *p++ = (char)r[i];
  off = (int32_t)(r[0] | r[1] << 8 | r[2] << 16 | (uint32_t)r[3] << 24);
  if (off) {
    *p++ = ' ';
    *p++ = off < 0 ? '-' : '+';
    p = fix(p, udiv((uint32_t)(off < 0 ? -off : off) + 50000, 100000), 1);
  }
  tone = r[6] | r[7] << 8;
  if (tone && !(tone & 0x8000)) {
    *p++ = ' ';
    p = fix(p, (uint32_t)tone, 1);
  }
  return p;
}

/* bin i's bar height in pixels, 1..BARH: the quick dB over the window's floor, 3/4 px each */
static int bar_h(sf_t *s, int i) {
  int v = s->lvl[i], h = s->qfl && v > s->qfl ? ((v - s->qfl) * 3) >> 2 : 0;
  if (h < 1) h = 1;
  if (h > BARH) h = BARH;
  return h;
}

#if defined(K6_SCAN_DSP_HOST) && defined(K6_SURF_DRAW_PAGE)
extern int k6_scan_draw_overlay(void *state, const uint16_t *glyphs);
static int draw(sf_t *s) {return k6_scan_draw_overlay(s, GLYPHS);}
#else
#ifdef K6_SURF_DRAW_PAGE_CODE
static int draw(sf_t *s, const uint16_t *glyphs) {
#else
static int draw(sf_t *s) {
  const uint16_t *glyphs=GLYPHS;
#endif
  const k6_api_t *api = s->api;
  uint8_t *b = s->bmp;
  int i, r, x, k;
  char *p;
  s->t_flush = s->now;
  for (i = 0; i < 16 * ROWS; i++) b[i] = 0;
  for (i = 0; i < NV; i++) {
    if (!bin_hz(s, i)) continue;
#ifdef K6_SCAN_DSP_HOST
    if (!s->wf_view)
#endif
    for (r = AX - bar_h(s, i); r < AX; r++) pair(b, i, r);
    pair(b, i, AX);                       /* the axis line */
  }
#ifdef K6_SCAN_DSP_HOST
  if (s->wf_view) wf_paint(s, b);
  else
#endif
  {
    /* the remembered peaks' carets, XOR over the bars: a bin's highest one, its tip (2 px) in row
       AX - 2 - h / 8 and its feet (2 more px) under it, "^"; one that would sit inside its own
       bar rides on top of it instead (inside a tall bar it was a notch Jeff couldn't see) */
    uint8_t *top = s->tmp;
    for (i = 0; i < NV; i++) top[i] = 0;
    for (k = 0; k < s->npm; k++) {
      pm_t *e = &s->pm[k];
      int j;
      if (!e->h || e->bad || (j = bin_of(s, e->f)) < 0) continue;
      if (e->h > top[j]) top[j] = e->h;
    }
    for (i = 0; i < NV; i++) {
      if (!top[i]) continue;
      r = AX - 2 - (top[i] >> 3);
      if (r + 1 >= AX - bar_h(s, i)) r = AX - bar_h(s, i) - 2;
      if (r < BAR0 - 2) r = BAR0 - 2;
      xpx(b, 2 * i, r), xpx(b, 2 * i + 1, r);
      xpx(b, 2 * i - 1, r + 1), xpx(b, 2 * i + 2, r + 1);
    }
  }
#ifdef K6_SCAN_DSP_HOST
  /* Show a small fixed band-edge cap above the graph wherever a valid
     frequency meets an empty/out-of-band bin. The tick is in rows 4-5,
     distinct from row 0's saved-repeater markers and rows 28-29's ticks.
     No additional RF reads are needed; this is only a visual cue. */
  for (i = 1; i < NV; i++) {
    int l = bin_hz(s, i - 1) != 0, r = bin_hz(s, i) != 0;
    if (l != r) {
      int j = r ? i : i - 1;
      pair(b, j, 4);
      pair(b, j, 5);
    }
  }
#endif
  for (i = 0, k = -1; i < s->nk; i++) {   /* known repeaters: a mark in row 0 */
    int j = bin_of(s, s->khz[i]);
    if (j < 0) continue;
    pair(b, j, 0);
    if (j == C) k = s->kslot[i];
  }
  x = 2 * C;
  px(b, x, AX + 1), px(b, x + 1, AX + 1), px(b, x, AX + 2), px(b, x + 1, AX + 2);
  for (i = 0; i < (int)sizeof TICKS / 2; i++) {   /* the axis's ticks, each side of the middle */
    uint32_t o = 1000u * TICKS[i];
    int j, e, big = TICKS[i] == 20 || TICKS[i] == 100 || TICKS[i] == 1000;
    if (o > U_HZ * SPANS[s->si]) break;
    for (e = -1; e <= 1; e += 2) {
      j = bin_of(s, e < 0 ? s->cen - o : s->cen + o);
      if (j < 0) continue;
      px(b, 2 * j + (e > 0), AX + 1);
      if (big) px(b, 2 * j + (e > 0), AX + 2);
    }
  }
  for (r = 0; r < 3; r++)
    for (i = x - 2 + r; i <= x + 3 - r; i++) px(b, i, r + 1);

  /* the title (Jeff 2026-11-12): the surfer, the band and its step, MON or HLD, a fixed gain,
     and the demodulator always at the far right ("<surfer>GMRS 12.5k <spk> G-12     DSB", 21
     columns). The glyphs need API level 9; before it '~' is the surfer, '*' MON (its key) and
     '=' HLD. Short of room the gain drops its G, then goes (line 5 said it when it was set) */
  x = api->level >= 9;
  if (x) api->lcd_glyphs(glyphs, 3);
  p = s->ln;
  *p++ = x ? (char)0x80 : '~';
  p = put(p, s->bd->name);
  *p++ = ' ';
  p = stepn(p, s->ch);
#ifdef K6_SCAN_DSP_HOST
  if (s->wf_view && p <= s->ln + 14) *p++ = ' ', *p++ = 'W', *p++ = 'F';
#endif
  if (s->mon || s->hold) {
    *p++ = ' ';
    *p++ = s->mon ? (x ? (char)0x81 : '*') : (x ? (char)0x82 : '=');
  }
  if (s->gx) {
    char t[5], *e = sint(t, GAIN_DB[s->gx - 1]);
    int n = e - t, room = 21 - 4 - (p - s->ln);       /* 4: a space and the longest mode */
    if (room >= n + 2) *p++ = ' ', *p++ = 'G';
    else if (room > n) *p++ = ' ';
    else n = 0;
    for (r = 0; r < n; r++) *p++ = t[r];
  }
  for (r = 0; MD_NAME[s->md][r]; r++) ;
  while (p < s->ln + 21 - r) *p++ = ' ';
  p = put(p, MD_NAME[s->md]);
  *p = 0;
  api->lcd_text(0, s->ln);
  p = mhz(s->ln, s->cen, cdec(s));
  *p++ = ' ';
  p = sint(p, s->sel_dbm);
  p = put(p, "dBm");
  if (s->audio) p = put(p, " RX");
  *p = 0;
  api->lcd_text(1, s->ln);
  if (k >= 0) {
    p = rt_info(s, k);
  } else {
    /* the axis's labels: the span at each end, the lens's edges under their ticks
       ("-1M   -20k +20k   +1M") */
    char t[8], *e = t;
    for (i = 0; i < 21; i++) s->ln[i] = ' ';
    s->ln[0] = '-';
    e = spanx(t, U_HZ * SPANS[s->si]);
    for (i = 0; t + i < e; i++) s->ln[1 + i] = t[i], s->ln[21 - (e - t) + i] = t[i];
    s->ln[20 - (e - t)] = '+';
    put(s->ln + 6, "-20k +20k");
    p = s->ln + 21;
  }
  *p = 0;
  api->lcd_text(5, (int32_t)(s->t_msg - s->now) > 0 ? s->msg : s->ln);
  api->lcd_wf(b, ROWS, 0);
  return api->lcd_flush();
}
#endif

#ifndef K6_SURF_DRAW_PAGE_CODE
#ifdef K6_SCAN_DSP_HOST
_Static_assert(sizeof(sf_t)+sizeof(pm_t)*NPM<=KM_SURF_HOST_RESERVE,
               "SURF host scratch overlaps IQ workspace");
int k6_main(const k6_api_t *api, uintptr_t zoom_hook, uint32_t surf_diag_flags) {
#else
int k6_main(const k6_api_t *api) {
#endif
  sf_t *s;
  uint32_t n, room;
  uint8_t *z;
  unsigned i;
  int k;
#if defined(K6_SCAN_DSP_HOST) && defined(K6_SURF_DRAW_PAGE)
  int draw_error=0;
#endif
#ifndef K6_SCAN_DSP_HOST
  int first_sweep = 1;
#endif
#if !defined(K6_SCAN_DSP_HOST) || defined(SURF_SCRIPT) || defined(SURF_AUTO_S)
  char *p;
#endif
  if (api->level < 6) return -3;
#ifdef K6_SCAN_DSP_HOST
  uint32_t run_start_ms = api->ms();
#endif
  /* the state, the bitmap and the remembered peaks in the store's free RAM: on the stack (with
     Aura's own calls under it) the 2,280 B a module has ran out, and the K6 rebooted at the end
     (stack_free=0 B, Jeff's run 2026-11-11 08:08Z) */
  z = (uint8_t *)api->scratch(&room);
#ifdef K6_SCAN_DSP_HOST
  /* All peaks must fit in the reserved prefix before the IQ callback. */
  if (!z || room < KM_SURF_HOST_RESERVE) return -4;
#else
  if (room < sizeof(sf_t)) return -4;
#endif
  for (i = 0; i < sizeof(sf_t); i++) z[i] = 0;
  s = (sf_t *)z;
  room -= sizeof(sf_t);
  s->api = api;
#ifdef K6_SCAN_DSP_HOST
  s->iq_hook=(km_surf_zoom_fn)zoom_hook;
#endif
  s->bmp = s->bm;
  s->fall = 1;                          /* carets fall in about a minute */
  s->pm = (pm_t *)(z + sizeof(sf_t));
  s->npm = room >> 3 < NPM ? (int)(room >> 3) : NPM;
  for (n = 0; n < (uint32_t)s->npm; n++) s->pm[n].h = 0;
  flux_rf_save(api, &s->saved);
  s->af = flux_rf_audio_mode(FLUX_RF_FM);
  s->audio = 1;
  audio(s, 0);
  {
    uint32_t hz = api->rx_hz();
    s->bd = &BANDS[2];
    for (i = 0; i < NBANDS; i++)
      if (hz >= BANDS[i].lo && hz <= BANDS[i].hi) s->bd = &BANDS[i];
    s->st = s->bd->st;
    s->si = s->bd->si;
    s->md = s->bd->am ? FLUX_RF_AM : FLUX_RF_FM;
    s->now = api->ms();
    rt_load(s);
    demod(s);
    window(s, hz);
#ifndef K6_SCAN_DSP_HOST
    p = put(s->ln, "surf ");
    p = put(p, s->bd->name);
    *p++ = ' ';
    p = mhz(p, hz, 3);
    *p++ = ' ';
    say_end(s, stepn(p, s->ch));
#endif
  }
#ifdef K6_SCAN_DSP_HOST
  /* Bounded, receive-only on-radio validation of the close-in view. */
  if((surf_diag_flags&255u) && s->iq_hook){
    surf_close_iq(s,surf_diag_flags&255u,(surf_diag_flags>>8)*1000u);
    goto surf_cleanup;
  }
#endif
  s->t_flush = api->ms() - FLUSH_MS;
  /* Show the module UI before the first receiver scan. The ordinary loop draws only after its
     first tune/read/keypad cycle; if that hardware path hangs, the user otherwise sees no screen. */
#ifdef K6_SCAN_DSP_HOST
#ifdef K6_SURF_DRAW_PAGE
  if ((draw_error=draw(s)) < 0) goto surf_cleanup;
#else
  (void)draw(s); /* keep screen, omit one-off bench diagnostics from Flash */
#endif
#else
  api->say("surf screen begin");
  if (draw(s) < 0) api->say("surf screen unavailable");
  else api->say("surf screen ready");
#endif
  while (!km_power_switch_off()) {
    s->now = api->ms();
#ifdef K6_SCAN_DSP_HOST
    if ((surf_diag_flags >> 8) && s->now - run_start_ms >= (surf_diag_flags >> 8) * 1000u) break;
#endif
    pm_fall(s);
    k = kp_event(s);
    if (s->qk) k = s->qk, s->qk = 0;   /* (one caught during a sweep comes first) */
#ifdef SURF_AUTO_S
    if (!k && !s->check && s->now - s->t_auto >= SURF_AUTO_MS) {
      k = 'A';
      s->t_auto = s->now;
    }
    if (s->now >= SURF_AUTO_S * 1000u) break;
#endif
#ifdef SURF_SCRIPT
    if (!k && s->now - s->t_auto >= SURF_SCRIPT_MS) {
      static const char SC[] = SURF_SCRIPT;
      s->t_auto = s->now;
      if (s->sc) {                    /* what the last key left */
        p = put(s->ln, "k");
        *p++ = SC[s->sc - 1];
        *p++ = ' ';
        p = mhz(p, s->cen, cdec(s));
        *p++ = ' ';
        p = sint(p, s->sel_dbm);
        *p++ = ' ';
        p = sint(p, s->sfl);
        p = put(p, " g");
        p = sint(p, s->gx);
        *p++ = ' ';
        p = put(p, s->bd->name);
        *p++ = ' ';
        say_end(s, stepn(p, s->ch));
      }
      if (!SC[s->sc]) break;
      k = SC[s->sc++];
    }
#endif
    if (k == 'X') break;
#ifdef K6_SCAN_DSP_HOST
    /* The center frequency is a deliberate user selection even when there
       is no carrier. This handoff only sets the RX-side VFO B configuration;
       the host still validates the frequency and owns all PTT/TX limits. */
    if (k == 'w' && api->level >= 16 && s->cen >= s->bd->lo && s->cen <= s->bd->hi) {
      uint8_t mode = (uint8_t)(s->md == FLUX_RF_AM ? 1 : s->md == FLUX_RF_DSB ? 2 : 0);
#else
    if (k == 'w' && s->parked && s->audio && s->sel_dbm >= s->sfl + SQ_DB &&
        api->level >= 16) {
      uint8_t mode = (uint8_t)(s->md == FLUX_RF_AM ? 1 : s->md == FLUX_RF_DSB ? 2 : 0);
#endif
      if (api->level >= 22) api->action_chirp(0);
      if (api->vfo_b_tune(s->cen, mode) == 0) {
        /* This was a LONG A/B press: retract its visual short-press
           preview without altering the retained SURF fall setting. */
        if (s->w_preview) s->fall = s->w_prev_fall;
        s->w_preview = 0;
        s->t_msg = 0;
        api->say("surf tuned VFO B");
        break;
      }
    }
    if (k == 'w' && api->level >= 22) api->action_chirp(1);
    if (k == 'w') {
      /* An unsupported long tune keeps its initial fall-rate change;
         do not advance the rate a second time at the hold threshold. */
      k = s->w_preview ? 0 : 'W';
      s->w_preview = 0;
    }
    if (k) {
      on_key(s, k);
      s->now = api->ms();
#ifdef K6_SURF_DRAW_PAGE
      if ((draw_error=draw(s)) < 0) goto surf_cleanup;
#else
      draw(s);                        /* (at once: the press shows before the next read) */
#endif
    }
#ifdef K6_SCAN_DSP_HOST
    if (s->qk) continue; /* process the IQ-return event before another RF sweep */
#endif
    if (s->check) check_bar(s);
    else if (s->parked) park_step(s);
    else {
#ifndef K6_SCAN_DSP_HOST
      if (first_sweep) api->say("surf first sweep begin");
#endif
      sweep_step(s);
#ifndef K6_SCAN_DSP_HOST
      if (first_sweep) api->say("surf first sweep done");
      first_sweep = 0;
#endif
    }
    s->now = api->ms();
#ifdef K6_SURF_DRAW_PAGE
    if (s->now - s->t_flush >= FLUSH_MS && (draw_error=draw(s))<0) goto surf_cleanup;
#else
    if (s->now - s->t_flush >= FLUSH_MS) draw(s);
#endif
  }
#ifdef K6_SCAN_DSP_HOST
surf_cleanup:
#endif
  /* put back the audio path, the demodulator and the gain; wait (up to 3 s) for the keys' release */
  flux_rf_restore(api, &s->saved, s->zif);
  if (s->mon) squelch(s, 0);
  flux_rf_restore_speaker(&s->saved);
  for (i = 0, n = 0; i < 300 && n < 5 && !km_power_switch_off(); i++) {
    n = kp_scan(s) ? 0 : n + 1;
    api->delay_us(10000);
  }
#ifdef SURF_AUTO_S
  /* the last bargraph, for the bench: "bar <middle MHz> <span> lens", then the bins, 32 a line,
     a letter a bin: its height a (1 px) to x (24 px), '-' outside the band; the screen shows it too */
  draw(s);
  p = put(s->ln, "bar ");
  p = mhz(p, s->cen, 4);
  *p++ = ' ';
  p = stepn(p, U_HZ * SPANS[s->si]);
  say_end(s, put(p, " lens"));
  for (p = s->ln, k = 0; k < NV;) {
    *p++ = bin_hz(s, k) ? (char)('a' - 1 + bar_h(s, k)) : '-';
    if (!(++k & 31) || k == NV) say_end(s, p), p = s->ln;
  }
#endif
#ifndef K6_SCAN_DSP_HOST
  p = put(s->ln, "end sw=");
  say_end(s, fix(p, (uint32_t)s->sweeps, 0));
#endif
#if defined(K6_SCAN_DSP_HOST) && defined(K6_SURF_DRAW_PAGE)
  if(draw_error<0)return draw_error;
#endif
  return s->sweeps;
}
#endif /* !K6_SURF_DRAW_PAGE_CODE */
