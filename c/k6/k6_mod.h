/* k6_mod: run a small native module from the K6's RAM, sent over the air.

   A module arrives as whitened L or XL packets with magic 0xAB
   (docs/k6-modules.md). De-whitened, each packet is

     0xAB, transfer id, chunk number, chunk count, data (len - 6 bytes), CRC-16 (big-endian)

   Magic 0xAE instead of 0xAB marks the same packet "reply wanted" (ARQ, images from 2026-11-06
   on): the K6 then answers over the air, on 440.850 MHz only, with 0xAF report packets
   (km_report_status / km_report_text below): which chunks are still missing, 2 s after the
   sender's last packet, and once the module has run, its result and its say lines.

   and the chunks, in order, make the module image:

     0  'K' '6' 'M' 1      magic and ABI major 1
     4  code length        u16, little-endian
     6  entry              u16, byte offset of the entry function in the code (even)
     8  serial             u32, must be newer than the last module this boot accepted
     12 API level, flags   u8 (the k6_api_t level it needs, at most KM_LEVEL), u8 (flags: 0, or
                           KM_F_LIB to keep it in the SPI library instead of running it, k6_lib.h),
                           u8 telemetry parts (0-12: with a reply-wanted upload, the K6 sends
                           this many 0xAF text packets of the module's say lines after it runs),
                           1 byte: the library slot with KM_F_LIB, else 0
     16 code               position-independent Thumb (clang -fropi), no data or bss
     16 + code length      SipHash-2-4 tag (8 bytes, little-endian) of bytes 0 .. 15 + code length
                           under the 16-byte key the library was built with (KM_KEY)

   The chunks land straight in the pager's message store, which the radio then lacks a message
   for: the first chunk of a new transfer empties the store (sp_init with 0 bytes), and the
   caller re-initialises it with sp_init once the transfer is over. Without KM_KEY (the CI
   build) every module is refused.

   The module runs on the caller's stack, once, as int entry(const k6_api_t *api): it reaches
   the radio only through the table. The table is append-only within ABI major 1.
   SPDX-License-Identifier: MIT */
#ifndef K6_MOD_H
#define K6_MOD_H
#include <stdint.h>

/* PA15 (POW_DET) goes high when the knob switch opens. */
static inline int km_power_switch_off(void) {
  return (*(volatile const uint32_t *)(uintptr_t)0x48000010u & (1u << 15)) != 0;
}
#ifdef __cplusplus
extern "C" {
#endif

#define KM_MAGIC 0xAB
#define KM_MAGIC_ARQ 0xAE           /* a module chunk, reply wanted */
#define KM_MAGIC_REPORT 0xAF        /* the K6's answer (L, 64 bytes) */
#define KM_TLM_MAX 12               /* telemetry parts at most */
#define KM_TLM_PART 57              /* text bytes a part */
#define KM_HDR 16
#define KM_TAG 8
#define KM_ABI 1
#ifndef KM_LEVEL
#define KM_LEVEL 23
#endif
/* Optional read-only installed-provider discovery (build opt-in
   K6_MODE_REGISTRY=1): API level 26 appends k6_api_t.mode_info below.
   The default image is unchanged (level 23 here; tools/k6_build.sh raises
   the ceiling for live/Data images, and the registry ceiling applies on
   top of that). No packet transmit path is involved. */
#if defined(K6_MODE_REGISTRY) && KM_LEVEL < 26
#undef KM_LEVEL
#define KM_LEVEL 26
#endif
/* Host-owned V1 KISS packet mailbox (build opt-in K6_PACKET_MAILBOX=1):
   API level 27 appends mb_version/stage_packet/poll_result/take_rx below.
   Requires K6_MODE_REGISTRY=1: the level-26 mode_info tail precedes the
   level-27 tail, so a 27 image always carries the 26 layout first. Levels
   1..25 are untouched, and 27 stays clear of the dev radio's different
   API29 extension slots: a module must call the tail only when
   api->level == 27, never merely >= 26. */
#if defined(K6_PACKET_MAILBOX) && !defined(K6_MODE_REGISTRY)
#error "K6_PACKET_MAILBOX requires K6_MODE_REGISTRY=1 (level-26 tail first)"
#endif
#if defined(K6_PACKET_MAILBOX) && KM_LEVEL < 27
#undef KM_LEVEL
#define KM_LEVEL 27
#endif
/* Append-only Sotto host tail: API28 resources, API29 async FSK,
   API30 microphone capture, and optional API31 native 4800 RX. These
   feature macros are supplied only by the matching firmware build. */
#if defined(K6_SOTTO_RESOURCES) && !defined(K6_PACKET_MAILBOX)
#error "K6_SOTTO_RESOURCES requires API26/27 (mode registry + packet mailbox)"
#endif
#if defined(K6_SOTTO_ASYNC_FSK) && !defined(K6_SOTTO_RESOURCES)
#error "K6_SOTTO_ASYNC_FSK requires K6_SOTTO_RESOURCES"
#endif
#if defined(K6_SOTTO_MIC) && !defined(K6_SOTTO_ASYNC_FSK)
#error "K6_SOTTO_MIC requires K6_SOTTO_ASYNC_FSK"
#endif
#if defined(K6_SOTTO_RESOURCES) && KM_LEVEL < 28
#undef KM_LEVEL
#define KM_LEVEL 28
#endif
#if defined(K6_SOTTO_ASYNC_FSK) && KM_LEVEL < 29
#undef KM_LEVEL
#define KM_LEVEL 29
#endif
#if defined(K6_SOTTO_MIC) && KM_LEVEL < 30
#undef KM_LEVEL
#define KM_LEVEL 30
#endif
#if defined(K6_FSK4800_RX) && KM_LEVEL < 31
#undef KM_LEVEL
#define KM_LEVEL 31
#endif
#if defined(K6_SPI_WORKSPACE) && KM_LEVEL < 32
#undef KM_LEVEL
#define KM_LEVEL 32
#endif
#if defined(K6_KEY_IDENTITY) && KM_LEVEL < 33
#undef KM_LEVEL
#define KM_LEVEL 33
#endif

/* API 26 installed-provider record: mode ID u16LE, capability flags,
   name length + 12 name bytes, max packet payload u16LE. Naturally aligned
   (18 bytes, no padding); repr(C)-compatible with the Rust host side. */
#define K6_MODE_PACKET_TX 0x01u
#define K6_MODE_PACKET_RX 0x02u
#define K6_MODE_VOICE 0x04u
#define K6_MODE_SOTTO_TEST 0x0100u
#define K6_MODE_SOTTO_RFTEST 0x0101u
/* Non-APRS packet-capable providers (outside native APRS and Sotto voice). */
#define K6_MODE_LOOPBACK_EMU 0x0200u
#define K6_MODE_FSK_1200 0x0201u
#define K6_MODE_PIGFSK 0x0202u
#define K6_MODE_MFSK_16 0x0203u
#define K6_MODE_ARCADE_NIM 0x0204u
/* Level-27 mailbox wire constants (mirrored from
   c/k6/mod/k6_packet_mailbox.h, which is authoritative for semantics;
   guarded so a module may include both headers). */
#ifndef K6MB_VERSION
#define K6MB_VERSION 1u
#endif
#ifndef K6MB_MAX_PAYLOAD
#define K6MB_MAX_PAYLOAD 128u
#endif
#ifndef K6MB_EMPTY
#define K6MB_EMPTY 0u
#define K6MB_STAGED 1u
#define K6MB_CLAIMED 2u
#define K6MB_COMPLETE 3u
#define K6MB_FAILED 4u
#endif
#ifndef K6MB_TX_SENT
#define K6MB_TX_SENT 0
#define K6MB_TX_FAILED 1
#define K6MB_TX_REFUSED 2
#endif
#ifndef K6MB_TNC_STAGED
/* k6_main return: exactly one packet staged, foreground released. */
#define K6MB_TNC_STAGED (-40)
#endif
typedef struct k6_mode_info {
  uint16_t mode_id;
  uint8_t flags;
  uint8_t name_len;
  char name[12];
  uint16_t max_payload;
} k6_mode_info_t;

struct km_explore_frame;
typedef struct k6_api {
  uint16_t abi, level;              /* KM_ABI, KM_LEVEL */
  void (*say)(const char *s);       /* a serial report line, "K6 MOD say <s>" (up to 60 chars) */
  uint32_t (*ticks)(void);          /* uptime in 100 us ticks, 16 bits: wraps every 6.5536 s */
  /* level 2: the receiver. Receive only: fd_write refuses the registers that switch the
     chip's state, power, PA and band GPIOs (0x30 0x33 0x36 0x37) and returns -1; tune is the
     way to move. After the module returns, the radio goes back to its own frequency and
     the pager's receive set-up. A module that uses these declares K6_MODULE_LEVEL 2. */
  uint16_t (*fd_read)(uint8_t reg);             /* FD6818 register */
  int (*fd_write)(uint8_t reg, uint16_t value); /* 0, or -1 if refused */
  void (*delay_us)(uint32_t us);                /* busy wait */
  void (*tune)(uint32_t hz, int wide);          /* receive on hz (band switch, PLL, filter, RX on) */
  uint32_t (*rx_hz)(void);                      /* the frequency the pager listens on */
  uint32_t (*ms)(void);                         /* ms since the module started, 32 bits (it sums
                                                   100 us ticks in ms and delay_us: a module that
                                                   calls neither for 6.5 s loses time) */
  int (*key_down)(void);                        /* 1 while any key is held: a long module's way out.
                                                   Live remote-UI images also return 2 + N while
                                                   the cable holds virtual key N (k6_live.py
                                                   KEY_NAMES order: 0-9 * # MENU EXIT UP DOWN
                                                   V/M A/B BAND SIDE1 SIDE2); test it as nonzero */
  void *(*scratch)(uint32_t *bytes);            /* RAM free while the module runs (the rest of the
                                                   module store, word aligned), its size in *bytes:
                                                   a module's tables and buffers, since it has no
                                                   statics and only about 700 B of stack */
  /* level 3: a guarded transmitter (Jeff OK'd a module TX API, 2026-11-06). tx_on keys up on
     the pager's own frequency (rx_hz) only, inside Aura's TX band lock (144-148, 420-450 MHz),
     FM, low power, no CTCSS, mic ADC off, for at most max_ms (clamped to 120 s on images after
     2026-11-07, for a 110.6 s WSPR frame; 20 s before): every other
     call (fd_write, delay_us, ms, ticks, key_down, tx_pa) checks the time and keys down when
     it is up, and the core keys down when the module returns. The module makes the modulation
     (REG_3B, the crystal value; the tone oscillator REG_70/71) and sends its own CW ID.
     REG_30/33/36/37 stay refused. A module that uses these declares K6_MODULE_LEVEL 3. */
  int (*tx_on)(uint32_t max_ms);                /* 0 on the air, -1 refused, -2 already on */
  void (*tx_off)(void);
  int (*tx_pa)(int on);                         /* PA on/off while keyed (CW keying, PLL locked);
                                                   -1 if not keyed */
  /* level 4 (2026-11-06): a cheap key check and the radio's calibration record. key_poll drives
     every keypad row at once and reads the four columns: about 5 us, against key_down's ~60 us
     (Aura's six-row scan with a 5 us wait a row), so a streaming module can check it in its hot
     loop. cal_read / cal_write: the calibration record in SPI flash (KM_CAL_ADDR, one 4 KB
     sector of its own, after sotto's codebooks), up to KM_CAL_BYTES; its format is
     c/k6/mod/k6_cal.h's. cal_write erases the sector and writes n bytes: once a module run,
     never while keyed. A module that uses these declares K6_MODULE_LEVEL 4. */
  int (*key_poll)(void);                        /* 1 while any key is held (2 + N: as key_down) */
  int (*cal_read)(void *buf, uint32_t n);       /* n (at most KM_CAL_BYTES), or -1 */
  int (*cal_write)(const void *buf, uint32_t n);/* 0, or -1 (twice this run, keyed, n too big) */
  /* level 5 (2026-11-07, Jeff approved): the SPI flash, for the repeater table (c/k6/rt.h).
     fl_read reads anywhere in 0x0F0000-0x1FFFFF (the table, sotto's codebooks, the calibration
     record); fl_prog programs up to 256 bytes inside one page and fl_erase erases one 4 KB
     sector, both inside the table's 64 KB (KM_FL_LO .. KM_FL_HI) only. The firmware refuses,
     with -1: anything outside those ranges, a program that crosses a page, any write while
     keyed, and more than KM_FL_ERASES erases in one module run (or one EXPLORE session). The
     three calls are rt_flash_t's (c/k6/rt.h) without its ctx. A module that uses these declares
     K6_MODULE_LEVEL 5. */
  int (*fl_read)(uint32_t addr, void *buf, uint32_t n);        /* 0, or -1 */
  int (*fl_prog)(uint32_t addr, const void *buf, uint32_t n);  /* 0, or -1 */
  int (*fl_erase)(uint32_t addr);                              /* 0, or -1 */
  /* level 6 (2026-11-07, for the WSPR modules' screens): the module's own screen while it runs.
     The firmware keeps six text lines of 21 characters (FONT_6X10, baselines y = 9, 19 .. 59;
     line 0 is an inverted title bar), a bar after any line's text, and a pointer to a waterfall
     in the module's memory: up to KM_WF_ROWS rows of 128 pixels (16 bytes, bit 7 of byte 0
     leftmost) from y = KM_WF_TOP down, in place of lines 2-4, ring[head] on top. The first
     three only fill that state; lcd_flush draws it all and sends it to the display (a whole
     frame: about 20-40 ms, so a few times a second at most). The pager's own screen comes back
     when the module returns. A module that must also run on older images reads api->level
     at run time and calls these only when it is 6 or more (K6_MODULE_LEVEL stays its other
     needs), so one build serves both. */
  void (*lcd_text)(int line, const char *s);                   /* 0-5; "" clears the line */
  void (*lcd_bar)(int line, uint32_t num, uint32_t den);       /* den 0 removes it */
  void (*lcd_wf)(const uint8_t *ring, int rows, int head);     /* rows 0 removes it */
  int (*lcd_flush)(void);                                      /* 0, or -1 (no display) */
  /* level 7 (2026-11-08, Jeff asked for it): the green RX LED by the volume knob (MCU PA3, Aura's
     G_LED). The pager blinks it once a packet while its modem receives (chip FSK and the coded
     4FSK session); a module may blink it for its own receive activity. The core turns it off
     when the module returns. Same run-time check as level 6 for a module that also runs on
     older images. */
  void (*led)(int on);                                         /* 1 lit, 0 dark */
  /* level 8 (2026-11-09, Jeff OK'd it): the radio's UTC clock, kept by the core from one module
     run to the next until a reboot (docs/k6-aprs-clock.md, "Making it the radio's clock").
     A module that hears the time (aisclk, aprsclk) hands it a fix: utc_ms, UTC milliseconds of
     day at the moment of the call (0 .. 86,399,999); date, day | month << 8 | year << 16
     (year in full, 2026; 0 for any part not known); w_ms, a bound: UTC is within w_ms of
     utc_ms. The core runs the fix on from its own uptime and widens the bound by 1 ms every
     4 s (250 ppm: the MCU's clock is an RC oscillator, AIS run 3 saw it 134 ppm fast and
     wandering +-100). A fix replaces the clock only if w_ms is no wider than the clock's
     bound at that moment, and date parts it lacks come from the old fix. clock_set returns 1
     taken, 0 kept the better fix it had, -1 refused (utc_ms past the day, or an image with no
     clock: the lean ones). clock_get fills whichever pointers aren't NULL and returns 0, or -1
     with no clock (none set since boot, the fix 59 hours old, or an image with none). Same
     run-time check as level 6 for a module that also runs on older images. */
  int (*clock_set)(uint32_t utc_ms, uint32_t date, uint32_t w_ms);
  int (*clock_get)(uint32_t *utc_ms, uint32_t *date, uint32_t *w_ms);
  /* level 9 (2026-11-12, for surf's surfer and speaker, Jeff picked them): the module's own
     glyphs on its screen. lcd_glyphs points the firmware at n (at most KM_GLYPHS) glyphs of
     KM_GLYPH_COLS columns each in the module's memory (valid until it returns or calls again;
     n 0 takes them away); a text line's byte 0x80 + k then draws glyph k in that character's
     cell: column c at x = 6 * cell + c (from one pixel left of the cell, so a glyph in cell 0
     starts at the screen's edge), bit r of a column the row y - 8 + r of a line whose
     baseline is y (bits 0-9: on the title bar, rows 1-10). It is drawn in the line's ink (dark
     on the title bar) over the line's text; the cell itself stays empty. Images before level 9
     show '?' for those bytes, so a module that also runs there reads api->level and writes
     plain text instead (same run-time check as level 6). */
  void (*lcd_glyphs)(const uint16_t *cols, int n);
  /* level 10: FD6818B generic fixed-frame FSK receive. These calls are supported only by
     the FD6818B build (chip ID 0x4829). RX frames contain eight raw FIFO words (16 bytes);
     this is a hardware FIFO primitive, not the legacy Blowfang packet modem or a wire-format
     compatibility promise. Start returns 0 or -1; ready returns 1/0; read returns 0 when a
     frame was consumed, -1 when unavailable or out is NULL. stop returns the chip to idle. */
  int (*fsk_rx_start)(void);
  int (*fsk_rx_ready)(void);
  int (*fsk_rx_read)(uint16_t *words);
  void (*fsk_rx_stop)(void);
  /* level 11 (FD6818B only): send one fixed 16-byte raw FSK FIFO frame. Requires
     a successful guarded tx_on(); returns 0 when the chip reports completion,
     -1 if unavailable/not keyed/timeout. The caller owns framing, rate limiting,
     acknowledgement, and the overall on-air duty-cycle budget. */
  int (*fsk_tx_send)(const uint16_t *words);
  /* level 12: append a validated PXK6 card to the non-executable card store.
     Available only in the SPI-library/full firmware. */
  int (*card_store)(const uint8_t *record, uint32_t bytes);
  /* level 13 (FD6818B only): bounded Bell 202 1200-baud AFSK modulation of
     NRZI bits at the already selected RX frequency. Requires tx_on(); at most
     1024 bits per call. The host owns PA/tone setup and teardown. */
  int (*afsk_tx_send)(const uint8_t *nrzi_msb_first, uint16_t bit_count);
  /* level 14: exclusive KISS byte stream on the programming-cable UART while
     a module runs. Enter suppresses text diagnostics; read is -1 when empty. */
  int (*kiss_mode)(int on);
  int (*serial_read)(void);
  int (*serial_write)(const uint8_t *bytes, uint16_t count);
  /* level 15: read a 212-byte serialized snapshot of Aura's live radio settings.
     Returns 212, or -1 if out is NULL or cap is too small. Offsets and field encoding
     are documented below; this is read-only and independent of Rust struct layout. */
  int (*settings_read)(uint8_t *out, uint16_t cap);
  /* level 16: install a receive-only SURF find in Aura VFO B and return to Aura B. mode:
     0 FM, 1 AM, 2 USB; accepts frequency in Hz. */
  int (*vfo_b_tune)(uint32_t hz, uint8_t mode);
  /* level 17: shared, stateless signal decoders. cw_* use caller-owned cw_t state from cwid.h;
     tone_decode converts one sample of FD6818 REG_68/69/6A into a standard CTCSS value in
     tenths of Hz or DCS code | RT_TONE_DCS | optional RT_TONE_DCS_INV. The caller owns detector
     setup, sampling cadence, and debounce. */
  void (*cw_init)(void *state);
  int (*cw_feed)(void *state, uint32_t ms, int keyed);
  int (*cw_flush)(void *state, uint32_t ms);
  int (*cw_call)(const char *text, char *call, uint8_t *flags);
  uint16_t (*tone_decode)(uint16_t r68, uint16_t r69, uint16_t r6a);
  /* level 18: managed FD6818 sub-audio scan. start saves/configures REG_51; step returns 0
     until two matching standard samples, then CTCSS tenths-Hz or DCS flags/code; stop restores
     REG_51. The host also stops it when the module exits. FD6818B only. */
  int (*tone_start)(void);
  int (*tone_step)(void);
  void (*tone_stop)(void);
  /* level 19: firmware-rendered EXPLORE header and animated eyes. */
  void (*lcd_explore_header)(const char *band, uint32_t found, int gaze);
  /* level 20: shared EXPLORE scan/ranking engine. State and bin floors remain in the
     module's scratch arena; these callbacks execute the common engine from host flash. */
  void (*explore_xs_defaults)(void *scan);
  int (*explore_xs_init)(void *scan, const struct k6_api *api, void *candidates,
                         uint8_t *mem, uint32_t bytes);
  int (*explore_xs_step)(void *scan);
  void (*explore_xs_close)(void *scan);
  void (*explore_xs_resume)(void *scan);
  void (*explore_ex_init)(void *state, void *entries, unsigned cap);
  void *(*explore_ex_view)(void *state, unsigned index);
  unsigned (*explore_ex_view_n)(const void *state);
  void (*explore_ex_tone)(void *state, uint32_t hz, uint16_t tone);
  void (*explore_ex_cw)(void *state, uint32_t hz, const char *call);
  /* level 21: compact host-rendered EXPLORE screen frame (7-row list, bars, eyes). */
  void (*lcd_explore_frame)(const struct km_explore_frame *frame);
  /* level 22: local action feedback; kind 0 success, 1 unavailable. */
  int (*action_chirp)(uint8_t kind);
  /* Level 23: atomically update the live APRS position and save through
     the normal settings store. Signed degrees * 100000. At most one
     changed position per module invocation; no TX or arbitrary writes.
     Returns 1 changed/saved, 0 unchanged, -1 refused. */
  int (*aprs_position_set)(int32_t lat, int32_t lon);
  /* Level 24: raw 2FSK. op 0 configure RX, 1 receive, 2 send while keyed.
     n=1..128 FIFO words; config=baud | (gain<<16), baud 1200/2400.
     Data-pack 4800 TX extension: op=2, n=33, gain=21 only; success
     returns 0 with PA off, failure returns negative. Caller supplies any
     sacrificial guard word and must tx_off after the session. No 4800 RX.
     Older hosts refuse the extension. Buffer must be in module scratch/arena.
     Caller supplies CRC/framing. */
  int (*fsk_configured)(uint32_t op, uint16_t *words, uint32_t n, uint32_t config);
  /* Level 25: cooperative cancellation for a live, token-bound foreground
     launch. Returns -1 when not launched with a cancellation token, 0
     while active, or 1 after a valid stop request. The host cannot
     interrupt native execution or bypass this module-owned check. A
     module should return cleanly (typically -125) when it sees 1.
     Do not use concurrently with level-14 exclusive KISS serial mode. */
  int (*cancel_poll)(void);
  /* Level 26 (opt-in K6_MODE_REGISTRY=1 only): read-only discovery of
     installed library module providers. mode_info(index, out) fills *out
     for the index-th validated provider in slot order and returns 1, 0
     past the end, or -1 on a null caller pointer, a busy SPI read, or a
     corrupted library entry. Only explicitly validated identities
     enumerate (SOTTO TEST voice, ID 0x0100; SOTTO RFTEST, ID 0x0101, only
     with the RFTEST opt-in); anything else yields no entry. The host
     performs SPI reads only (kl_info); it never loads or runs module code,
     asserts no packet TX, and never transmits. A module must feature-test
     api->level >= 26 and never call this with api->mode_info == NULL on
     older images. */
  int (*mode_info)(uint32_t index, k6_mode_info_t *out);
  /* Level 27 (opt-in K6_PACKET_MAILBOX=1 only): host-owned V1 packet
     mailbox (c/k6/mod/k6_packet_mailbox.h). mb_version must read exactly
     K6MB_VERSION (1); the TNC refuses to stage otherwise. Phase split,
     never nested: stage_packet/poll_result/take_rx are the TNC phase
     (called only while the TNC module runs, tnc_active==1);
     claim_packet/complete_packet/publish_rx are the provider phase
     (called only from the K6_ACTION(35) provider run after the TNC
     returned, tnc_active==0). stage_packet copies mode_id's frame (at
     most 128 bytes) into host storage and returns 0, or negative
     fail-closed (busy/too long/refused). The TNC then RETURNS -40
     (K6MB_TNC_STAGED, releasing UART/foreground); the host runs the
     provider entry action afterwards, never nested. poll_result fills
     the TX slot generation/state/result without consuming them.
     claim_packet copies the staged payload for the exact (mode_id,
     generation) pair into out (at most cap bytes) and moves the slot
     STAGED->CLAIMED; complete_packet records the provider TX result
     (K6MB_TX_*); publish_rx queues one received frame into the RX ring
     for a later take_rx. Every callback is NULL on images below level
     27; dev-radio API29 images assign different functions to tail
     slots, so a module must feature-test api->level == 27 exactly and
     never call any of these when the test fails. */
  uint32_t mb_version;
  int (*stage_packet)(uint16_t mode_id, const uint8_t *bytes, uint16_t len);
  int (*poll_result)(uint32_t *generation, uint32_t *state, int32_t *result);
  int (*take_rx)(uint8_t *out, uint16_t cap, uint16_t *mode_id, unsigned *len);
  int (*claim_packet)(uint16_t mode_id, uint32_t generation, uint8_t *out,
                       uint16_t cap, unsigned *len);
  int (*complete_packet)(uint32_t generation, int32_t result);
  int (*publish_rx)(uint16_t mode_id, const uint8_t *bytes, uint16_t len);
  /* API 28+ LIVE SOTTO: appended AFTER API26 discovery and API27 KISS mailbox.
     ABI versions 26 and 27 must retain their exact sizes/offsets. The
     experimental API29 radio test has an INCOMPATIBLE header at slots 26..29;
     never load that binary against this host or reinterpret its pointers. */
  /* Level 28: read-only typed codebook K6CB and selected K6SC resource deck.
     The host validates an authorized slot, bounds and CRC. None of these
     callbacks may be used to write flash. */
  int (*resource_open)(uint32_t slot);
  int (*resource_read)(uint32_t kind, uint32_t off, void *buf, uint32_t n);
  /* Level 29: guarded 33-word finite FSK start(0)/poll(1)/abort(2). Caller
     owns a bounded TX lease. No refilling or continuous RF is implied.
     In opt-in cooperative-preload hosts, start(0) retains the caller's
     scratch-backed words pointer and reads it during subsequent poll(1)
     calls. The 33 words MUST remain aligned, inside authorized module scratch,
     stable and immutable until poll returns 1 or an explicit abort. Existing
     Sotto sl_peek slots satisfy this rule; temporary/transient buffers do not. */
  int (*fsk_async)(uint32_t op, const uint16_t *words, uint32_t n);
  /* Level 30: typed 644-byte microphone ISR ring (start0/stop1/peak2/PTT3).
     Requires independently guarded timer vector, cable/PTT and PA checks. */
  int (*mic_stream)(uint32_t op, void *ring, uint32_t bytes);
  /* Level 31, opt-in experimental native 4800-baud B-chip 33-word RX.
     28-30 may be unavailable on research builds: modules MUST check
     each operation's return rather than assuming those services work.
     op 0 arm (cfg=0 default 4-word threshold, or 1..7); ptr ignored.
     op 1 non-blocking pump: 0 in progress, 33 complete (66 raw bytes
     written to the aligned, caller-owned scratch buffer), negative on
     refusal, cancellation, PTT, timeout or invalid arguments. cfg must 0.
     op 2 stop and restore RFIC RX registers. No PA/TX, no ISR/heap use,
     no 4800 support added to the legacy level-24 fsk_configured API.
     The caller validates FDV1 CRC/epoch and controls rearming and audio.
     Not yet physically validated on FD6818B silicon. */
  int (*fsk4800_rx)(uint32_t op, uint16_t *words33, uint32_t cfg);
  /* API 32, opt-in K6_SPI_WORKSPACE: exactly one temporary NOR-sector
     lease in the host-reserved system bank. No arbitrary SPI addresses.
     open(capacity) returns 0 or -1; only one open each module run.
     read/write offset 0..capacity, chunks 1..128; write must be
     sequential, no rewrite and NO persistent semantics. The host
     checks a signed K6RS requirement before offering a lease.
     Reads and writes must use module scratch pointers. Always close;
     the host revokes any leftover lease on module return. */
  int (*workspace_open)(uint32_t bytes);
  int (*workspace_read)(uint32_t off, void *dst, uint32_t n);
  int (*workspace_write)(uint32_t off, const void *src, uint32_t n);
  void (*workspace_close)(void);
  /* API level 33: v1 id of the physical key held now (order of FLUX_KEY_* in
     c/common/flux_mod_v1.h), or -1. Present only in builds with the level-33 patch. */
  int (*key_identity)(void);
} k6_api_t;

#define KM_SETTINGS_BYTES 212u
#define KM_SETTINGS_SQL_LEVEL 0u
#define KM_SETTINGS_TAIL_ELIMINATION 1u
#define KM_SETTINGS_BUSY_LOCK 2u
#define KM_SETTINGS_TX_FORBID 3u
#define KM_SETTINGS_KEY_AUTOLOCK 4u
#define KM_SETTINGS_DUAL_STANDBY 5u
#define KM_SETTINGS_VOX_SWITCH 6u
#define KM_SETTINGS_VOX_LEVEL 7u
#define KM_SETTINGS_TOT_LEVEL 8u
#define KM_SETTINGS_BEEPS 9u
#define KM_SETTINGS_ROGER_TONE 10u
#define KM_SETTINGS_RESERVED_11 11u /* legacy SCRM setting byte, always zero */
#define KM_SETTINGS_CONTRAST 12u
#define KM_SETTINGS_RTONE 13u
#define KM_SETTINGS_SCAN_MODE 14u
#define KM_SETTINGS_RIT_OFFSET 15u
#define KM_SETTINGS_SAVE_LEVEL 16u
#define KM_SETTINGS_BACKLIGHT_TIME 17u
#define KM_SETTINGS_CHANNEL_DISPLAY 18u
#define KM_SETTINGS_SIDE1_SHORT 19u
#define KM_SETTINGS_SIDE1_LONG 20u
#define KM_SETTINGS_SIDE2_SHORT 21u
#define KM_SETTINGS_SIDE2_LONG 22u
#define KM_SETTINGS_BAND_SHORT 23u
#define KM_SETTINGS_BAND_LONG 24u
#define KM_SETTINGS_RESERVED_25 25u /* retired ANI-TX flag; written zero */
#define KM_SETTINGS_RPTR_DELAY 26u
#define KM_SETTINGS_VOX_DELAY 27u
#define KM_SETTINGS_BOOT_DISPLAY 28u
#define KM_SETTINGS_BOOT_SOUND 29u
#define KM_SETTINGS_BOOT_TEXT1 30u /* 16 bytes */
#define KM_SETTINGS_BOOT_TEXT2 46u /* 16 bytes */
#define KM_SETTINGS_BOOT_TUNE 62u  /* 48 pairs: tone index, duration */
#define KM_SETTINGS_BATTERY_CAL 158u /* uint16 LE */
#define KM_SETTINGS_BAND_LOCK 160u
#define KM_SETTINGS_BK_RESERVED 161u
#define KM_SETTINGS_BK_IN 162u
#define KM_SETTINGS_APRS_CALLSIGN 163u /* 7 bytes, NUL terminated */
#define KM_SETTINGS_APRS_LAT 170u      /* signed int32 LE, degrees * 100000 */
#define KM_SETTINGS_APRS_LON 174u      /* signed int32 LE, degrees * 100000 */
#define KM_SETTINGS_APRS_PATH 178u
#define KM_SETTINGS_APRS_FREQ 179u     /* uint32 LE, Hz */
#define KM_SETTINGS_APRS_DEV_INFO 183u
#define KM_SETTINGS_APRS_DEV_NAME 184u /* 7 bytes, NUL terminated */
#define KM_SETTINGS_APRS_BAT_VOLT 191u
#define KM_SETTINGS_APRS_COMMENT 192u  /* 17 bytes, NUL terminated */
#define KM_SETTINGS_APRS_SSID 209u
#define KM_SETTINGS_APRS_SYMBOL 210u
#define KM_SETTINGS_APRS_POWER 211u
/* Scalar booleans are 0/1. Multi-byte integers are little-endian; APRS coordinates
   are signed int32 in degrees * 100000. Unused/reserved bytes are preserved as-is. */

#define KM_GLYPH_COLS 6
#define KM_GLYPHS 8

#define KM_DATE(day, mon, yr) ((uint32_t)(day) | (uint32_t)(mon) << 8 | (uint32_t)(yr) << 16)
#define KM_DAY_MS 86400000u

#define KM_WF_TOP 21                /* lcd_wf's first pixel row */
#define KM_WF_ROWS 30

/* API 21 EXPLORE view frame. The module owns this record until the next lcd_explore_frame
   call; the host renders it through the normal LCD flush path. */
#define KM_EXPLORE_ROWS 7
typedef struct km_explore_row {
  uint32_t hz;
  int32_t off_hz;
  uint16_t overs, tone;
  int16_t hi;
  int8_t score;
  uint8_t flags, grade;
  char call[10];
} km_explore_row_t;
typedef struct km_explore_frame {
  uint8_t view, band, gaze, selected, count;
  uint32_t found, sweeps, scan_hz;
  int16_t level;
  uint8_t pad[2];
  km_explore_row_t rows[KM_EXPLORE_ROWS];
} km_explore_frame_t;

#define KM_FL_LO 0x0F0000u          /* the repeater table: fl_prog and fl_erase */
#define KM_FL_HI 0x100000u
#define KM_FL_READ_HI 0x200000u     /* fl_read: KM_FL_LO up to here */
#define KM_FL_ERASES 32u

#define KM_CAL_ADDR 0x10F000u
#define KM_CAL_BYTES 64u

/* A module's name, for the module list (the release plan, Jeff 2026-11-13; k6_lib.h kl_info):
   K6_MODULE_NAME("SURF") once in the source, up to 12 characters (the list shows A-Z, 0-9,
   space and - / .). module.ld puts the block first in the code, so the name sits at a fixed
   place in a library slot (slot + 16) and nothing has to be loaded to read it. */
typedef struct {
  char magic[4];                    /* 'K' '6' 'N' 'M' */
  char name[12];                    /* NUL padded */
} km_name_t;
/* Native Mac test harnesses use Mach-O; radio cross builds retain ELF sections. */
#ifdef __APPLE__
#define K6_MODULE_SECTION(name) __attribute__((used, section("__DATA," name)))
#else
#define K6_MODULE_SECTION(name) __attribute__((used, section(name)))
#endif
#define K6_MODULE_NAME(s) \
  K6_MODULE_SECTION(".k6name") const km_name_t k6_module_name = {{'K', '6', 'N', 'M'}, s}

/* Stable extension action IDs 32..254. One registration per module in v1.
   The registration explicitly exports the standard entry as an action.
   Additional callbacks can use a versioned action table in a later ABI. */
#define K6_ACTION(id) \
  K6_MODULE_SECTION(".k6action") const uint8_t k6_action[8] = {'K','6','A',1,id,0}
#define K6_ACTION_SURF_OPEN 32
#define K6_ACTION_VFO_OPEN 33
#define K6_ACTION_EXPLORE_OPEN 34
/* Provider packet entry: the host dispatcher runs this action in the
   selected installed provider module after the TNC returned (never
   nested). The provider claims the staged mailbox packet, verifies
   identity/capability, transmits, and reports a result. */
#define K6_ACTION_PACKET_PROVIDER 35
/* REG 0x67 bits 8:1 = RSSI in dB above -174 dBm (as Aura's get_rssi) */
#define KM_RSSI_DBM(reg67) ((int)(((reg67) & 0x1FF) >> 1) - 174)

/* km_packet results */
enum {
  KM_NOT_MINE = 0,                  /* not a module packet: hand it to the pager */
  KM_CHUNK = 1,                     /* a new chunk stored */
  KM_DUP = 2,                       /* a chunk already held */
  KM_READY = 3,                     /* the last chunk: the module checks; km_run it */
  KM_BAD_CRC = -1,
  KM_BAD_CHUNK = -2,                /* chunk number or count out of range for the store */
  KM_BAD_HDR = -3,                  /* magic, ABI, API level, entry or length wrong */
  KM_BAD_TAG = -4,                  /* the SipHash tag doesn't check: not ours */
  KM_NO_KEY = -5,                   /* this build has no key: modules are off */
  KM_OLD = -6                       /* serial not newer than the last one run (a replay) */
};

typedef struct {
  uint8_t xfer, have, count, active;   /* transfer id, chunks held / expected, 1 while partway */
  int8_t last;                         /* the last km_packet result */
  uint8_t chunk;                       /* the last chunk number seen */
  uint16_t code_len;                   /* from the header, once the module checks */
  uint32_t serial;                     /* of the last module accepted */
  uint8_t reply;                       /* 1: this transfer's chunks came as 0xAE (reply wanted) */
  uint8_t tlm;                         /* telemetry parts the module's header asks for */
  uint8_t missing;                     /* chunks of this transfer not yet held */
  uint8_t pad;
} km_status_t;

/* The K6's report packet (KM_MAGIC_REPORT), L: 64 bytes, whitened with PN9 like every packet,
   CRC-16/CCITT-FALSE of bytes 0..61 in 62..63 (big-endian). De-whitened:
     0 0xAF   1 kind (KM_REP_*)   2 report seq (counts every report this boot)
     3 part   4 parts             (status = part 0; text parts 1..parts-1)
   kind STATUS:
     5 xfer  6 have  7 count  8 r (the last km_packet result, int8)  9 state (KM_ST_*)
     10..13 serial (u32 LE, of the module once it checked)
     14..45 missing chunks: bit i of byte i/8 set = chunk i not held (resend it)
     46..51 the station's call, ASCII, NUL padded
     52..55 the module's return value (int32 LE)  56..59 ms it ran  60..61 stack_free (u16 LE)
   kind TEXT: 5..61 text (KM_TLM_PART bytes, NUL padded): the module's say lines, '\n' after each */
enum { KM_REP_STATUS = 1, KM_REP_TEXT = 2 };
enum { KM_ST_PARTWAY = 0, KM_ST_RAN = 1, KM_ST_REFUSED = 2 };

/* payload: the packet as received (whitened), len 64 or 128. arena: the message store. */
int km_cable_packet(const uint8_t *payload, int len, void *arena, unsigned arena_bytes);
int km_packet(const uint8_t *payload, int len, void *arena, unsigned arena_bytes);
/* Cable packets can arrive with little room below Aura's current application stack. */
int km_packet_on_stack(const uint8_t *payload, int len, void *arena, unsigned arena_bytes);
/* Last km_packet CRC: calculated CRC in bits 31..16, received CRC in bits 15..0. */
uint32_t km_crc_diag(void);
/* After KM_READY: run the module once and return what it returned (-100 if none is ready,
   or on a machine that can't run Thumb code). */
int km_run(void *arena, const k6_api_t *api);
/* Run a checked module on a caller-provided, word-aligned stack top. */
int km_run_on_stack(void *arena, const k6_api_t *api, void *stack_top);
/* Call a host callback on the suspended caller stack while a module runs on its own stack. */
void km_call_host_stack(void (*fn)(void *), void *arg, void *stack_top);
void km_call_on_stack(void *stack_top, void (*fn)(void *), void *arg);
void km_reset(void);                  /* drop a transfer partway */
void km_cable_begin(void);             /* reset the loader and clear radio packet-yield hook */
void km_init(void);                    /* initialize loader state once at firmware startup */
uint32_t km_serial_highwater(void);    /* read-only cable installer replay floor */
int km_armed(void);                   /* 1 while km_run would run a module */
const km_status_t *km_status(void);
/* The report packets, whitened and ready for the chip's FIFO (64 bytes). status: from km_status
   and the chunks held; call: up to 6 characters. text: n bytes of tlm at part (1..parts-1). */
void km_report_status(uint8_t out[64], uint8_t seq, uint8_t parts, uint8_t state, const char *call,
                      int32_t ret, uint32_t ms, uint16_t stack_free);
void km_report_text(uint8_t out[64], uint8_t seq, uint8_t part, uint8_t parts, const char *text,
                    unsigned n);
/* For the SPI library (k6_lib.c): the tag check alone (0, KM_NO_KEY or KM_BAD_TAG), and arming
   km_run for a checked image already in the block (air 0: from the library, no serial check and
   no upload reply: k6_lib.h) */
int km_tag_check(const uint8_t *a, unsigned code);
/* Verify an exact standalone live RAM envelope, API 1–2 only; return code bytes or KM_*. */
int km_live_verify(const uint8_t *a, unsigned n);
int km_live_lib_verify(const uint8_t *a, unsigned n);
int km_capability_proof(const uint8_t record[16], const uint8_t nonce[16], uint8_t tag[8]);
/* Run the last module again (Jeff, 2026-11-10: a key re-runs it instead of a resend). The image
   that ran is still at a (the core keeps it until the store is wanted again); this checks its
   SipHash tag again (it covers the header, so the header's own checks hold from its arrival),
   so a module that wrote over its own code, or anything else that wrote into the block since,
   is refused, and arms km_run as a library load does (no serial check, no upload reply). A
   library image or a code page (byte 13 set) is refused. The code length, or KM_BAD_HDR (also:
   longer than cap) / KM_BAD_TAG / KM_NO_KEY. */
int km_again(const uint8_t *a, unsigned cap);
void km_arm(const uint8_t *a, int air);
/* SipHash-2-4 (Aumasson and Bernstein), for the tag and the tests */
uint64_t km_siphash(const uint8_t key[16], const uint8_t *m, unsigned n);

#ifdef __cplusplus
}
#endif
#endif
