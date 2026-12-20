/* flux_mod_v1.h: Flux module API v1 (ABI 2), one table for every target.
 *
 * STATUS: DRAFT for review, 2026-12-19. Nothing implements it yet. It is not
 * compiled into any firmware and not committed.
 *
 * It replaces the level-numbered k6_api_t (c/k6/k6_mod.h, levels 1-32) for new
 * modules, and the U2M table (radios/uv21/mod/uv21_mod.h) on UV-21. Existing
 * modules run through a shim the firmware builds from k6_api_t (see the end).
 *
 * Rules:
 *  - A module calls services. It never touches registers, GPIO or flash directly.
 *  - Check flux_has(api, FLUX_CAP_...) before a service. A service the target lacks
 *    returns FLUX_E_UNSUPPORTED. It never succeeds silently.
 *  - The table is append-only within ABI 2. A new service gets a new capability bit
 *    and an entry at the end. No field moves.
 *  - The screen takes roles (FLUX_ROLE_*), never colours or fonts. The firmware
 *    applies the theme.
 *  - SPDX-License-Identifier: MIT */
#ifndef FLUX_MOD_V1_H
#define FLUX_MOD_V1_H
#include <stdint.h>

#define FLUX_ABI 2u

/* Return codes. Calls that return a count use 0 and positive numbers for success. */
#define FLUX_OK 0
#define FLUX_E_UNSUPPORTED (-1) /* the target does not provide this service */
#define FLUX_E_REFUSED (-2)     /* policy: band lock, keyed, not allowed now */
#define FLUX_E_BUSY (-3)        /* another owner holds the resource */
#define FLUX_E_RANGE (-4)       /* bad argument, or outside the module's bounds */

/* Capabilities. Names match config/k6-targets.json where one exists. */
#define FLUX_CAP_FSK_RAW        (1u << 0)  /* fsk_raw */
#define FLUX_CAP_AFSK           (1u << 1)  /* afsk */
#define FLUX_CAP_TXDOG          (1u << 2)  /* txdog: TX watchdog */
#define FLUX_CAP_SPILIB         (1u << 3)  /* spilib: installed module library */
#define FLUX_CAP_HW_PWM_LED     (1u << 4)  /* hw_pwm_led */
#define FLUX_CAP_NATIVE_INBOX   (1u << 5)  /* native_inbox */
#define FLUX_CAP_COLOR_DISPLAY  (1u << 6)  /* color_display */
#define FLUX_CAP_DUAL_PANE_VFO  (1u << 7)  /* dual_pane_vfo */
#define FLUX_CAP_MODULAR_APPS   (1u << 8)  /* modular_apps */
#define FLUX_CAP_TX             (1u << 9)  /* guarded transmit (tx_on) */
#define FLUX_CAP_KEY_EVENTS     (1u << 10) /* key_event: typed press/long/release */
#define FLUX_CAP_THEMED_SCREEN  (1u << 11) /* screen_* calls, firmware theme */
#define FLUX_CAP_SOUND          (1u << 12) /* beep, tone, speaker */
#define FLUX_CAP_STORE          (1u << 13) /* store_read / store_write */
#define FLUX_CAP_SETTINGS_WRITE (1u << 14) /* settings_write (allow-listed keys) */
#define FLUX_CAP_INBOX          (1u << 15) /* inbox_post, notify */
#define FLUX_CAP_PACKET_MAILBOX (1u << 16) /* stage/poll/take (TNC side) */
#define FLUX_CAP_PACKET_PROVIDER (1u << 17) /* claim/complete/publish_rx */
#define FLUX_CAP_MODE_REGISTRY  (1u << 18) /* mode_info */
#define FLUX_CAP_SERIAL_KISS    (1u << 19) /* kiss_mode, serial_read/write */
#define FLUX_CAP_RAW_RF         (1u << 20) /* fd_read / fd_write: receive-only, for the few modules that need it */
#define FLUX_CAP_CLOCK          (1u << 21) /* clock_set / clock_get */
#define FLUX_CAP_BACKGROUND     (1u << 22) /* FLUX_ENTRY_TICK, a budgeted background task (later) */
/* Shared decoders come from feature packs (proposed split, to confirm: CW and
   tone in Data, detection in Scan). Without the pack the service is absent and
   the module runs its own built-in decoder. */
#define FLUX_CAP_DECODE_CW      (1u << 23) /* cw_feed / cw_flush */
#define FLUX_CAP_DECODE_TONE    (1u << 24) /* tone_sample: CTCSS / DCS */
#define FLUX_CAP_DETECT_SCAN    (1u << 25) /* detect_*: shared signal detection and ranking (SURF, EXPLORE) */
/* CardLink + color row-blit extensions (appended to preserve ABI layout). */
#define FLUX_CAP_FSK_RX         (1u << 26) /* fsk_rx_start/ready/read/stop */
#define FLUX_CAP_FSK_TX         (1u << 27) /* fsk_tx_frame */
#define FLUX_CAP_CARD_STORE     (1u << 28) /* card_count/card_read_slot/card_store_record */
#define FLUX_CAP_RGB565_ROW     (1u << 29) /* rgb565_row */

/* Keys. Ids follow the K6's KEY_NAMES order (tools/k6_live.py). Targets without a
   key map to FLUX_E_UNSUPPORTED or report no event for it. */
enum {
  FLUX_KEY_0 = 0, FLUX_KEY_1, FLUX_KEY_2, FLUX_KEY_3, FLUX_KEY_4,
  FLUX_KEY_5, FLUX_KEY_6, FLUX_KEY_7, FLUX_KEY_8, FLUX_KEY_9,
  FLUX_KEY_STAR, FLUX_KEY_POUND, FLUX_KEY_MENU, FLUX_KEY_EXIT,
  FLUX_KEY_UP, FLUX_KEY_DOWN, FLUX_KEY_VM, FLUX_KEY_AB,
  FLUX_KEY_BAND, FLUX_KEY_SIDE1, FLUX_KEY_SIDE2,
  /* appended for UV-21 (bring-up KEY_NAMES: CENTER, SIDE MID). Earlier ids unchanged. */
  FLUX_KEY_SELECT, FLUX_KEY_SIDE3,
  FLUX_KEY_COUNT
};
enum { FLUX_KEY_PRESS = 1, FLUX_KEY_LONG = 2, FLUX_KEY_RELEASE = 3 };
enum { FLUX_SRC_PHYSICAL = 0, FLUX_SRC_CABLE = 1 }; /* a cable key is a virtual key */

typedef struct {
  uint8_t key;     /* FLUX_KEY_* */
  uint8_t kind;    /* FLUX_KEY_PRESS, _LONG or _RELEASE */
  uint8_t source;  /* FLUX_SRC_* */
  uint32_t at_ms;  /* module ms when it happened */
} flux_key_event_t;

/* Screen roles. Values match K6_COLOR_* in c/k6/k6_display.h. */
enum {
  FLUX_ROLE_BG = 0, FLUX_ROLE_FG = 1, FLUX_ROLE_MUTED = 2,
  FLUX_ROLE_HEADER_BG = 3, FLUX_ROLE_HEADER_FG = 4, FLUX_ROLE_ACCENT = 5,
  FLUX_ROLE_RX_ACTIVE = 6, FLUX_ROLE_TX_ACTIVE = 7, FLUX_ROLE_WARN = 8,
  FLUX_ROLE_ERR = 9
};

/* Display geometry, same field order as k6_disp_info_t. */
typedef struct {
  uint16_t width, height; /* pixels */
  uint8_t cols, rows;     /* logical text cells */
  uint8_t bpp;            /* 1 mono, 16 RGB565 */
  uint8_t flags;          /* bit 0 colour, bit 1 dual pane */
} flux_disp_t;

enum { FLUX_BEEP_SUCCESS = 0, FLUX_BEEP_UNAVAILABLE = 1 };
enum { FLUX_NOTE_INFO = 0, FLUX_NOTE_WARN = 1, FLUX_NOTE_ERR = 2 };
enum { FLUX_INBOX_SYS = 0, FLUX_INBOX_RADIO = 1, FLUX_INBOX_MODEM = 2 };

#define FLUX_STORE_MAX 1024u   /* bytes of the module's own record */
#define FLUX_SETTINGS_BYTES 212u

typedef struct flux_v1 {
  /* header */
  uint16_t abi;          /* FLUX_ABI */
  uint16_t reserved;
  uint32_t caps;         /* FLUX_CAP_* this target provides */
  uint32_t build_id;     /* the radio's build, for logs */

  /* core: every module */
  void (*say)(const char *line);
  uint32_t (*ms)(void);                    /* ms since the module started */
  void (*delay_us)(uint32_t us);           /* busy wait */
  int (*cancel_requested)(void);           /* 1 once the user asked it to stop: return soon */

  /* receive. tune moves the pager; the firmware restores the pager's frequency on return. */
  int (*tune)(uint32_t hz, int wide);
  uint32_t (*rx_hz)(void);
  int (*rssi_dbm)(void);                   /* signed dBm */

  /* transmit (FLUX_CAP_TX). The firmware owns PTT, band locks and the watchdog. */
  int (*tx_on)(uint32_t max_ms);           /* 0 on air, FLUX_E_REFUSED, FLUX_E_BUSY */
  void (*tx_off)(void);
  int (*tx_pa)(int on);

  /* keys (FLUX_CAP_KEY_EVENTS) */
  int (*key_event)(flux_key_event_t *out); /* 1 event, 0 none */
  int (*key_held)(uint8_t key);            /* 1 while held; cheap, for hot loops */

  /* screen (FLUX_CAP_THEMED_SCREEN): rows are 0 .. rows-1 from disp_info */
  int (*disp_info)(flux_disp_t *out);
  int (*screen_text)(uint8_t row, uint8_t role, const char *s);
  int (*screen_bar)(uint8_t row, uint32_t num, uint32_t den); /* den 0 removes it */
  int (*screen_wf)(const uint8_t *ring, uint8_t rows, uint8_t head);
  int (*screen_flush)(void);               /* a whole frame: a few times a second at most */

  /* sound (FLUX_CAP_SOUND) */
  int (*beep)(uint8_t kind);               /* FLUX_BEEP_*; honours the radio's beep settings */
  int (*tone)(uint32_t hz, uint32_t ms);
  int (*speaker)(int on);

  /* store (FLUX_CAP_STORE): this module's own record, up to FLUX_STORE_MAX bytes */
  int (*store_read)(uint32_t off, void *buf, uint32_t n);
  int (*store_write)(uint32_t off, const void *buf, uint32_t n);

  /* settings: read is the 212-byte snapshot; write takes allow-listed keys only */
  int (*settings_read)(uint8_t *out, uint16_t cap);
  int (*settings_write)(uint16_t key, int32_t value);

  /* inbox and notices (FLUX_CAP_INBOX) */
  int (*inbox_post)(uint8_t kind, const char *from, const char *text);
  int (*notify)(uint8_t level, const char *text);

  /* clock (FLUX_CAP_CLOCK): same rules as k6_api_t level 8 */
  int (*clock_set)(uint32_t utc_ms, uint32_t date, uint32_t w_ms);
  int (*clock_get)(uint32_t *utc_ms, uint32_t *date, uint32_t *w_ms);

  /* packet mailbox, TNC side (FLUX_CAP_PACKET_MAILBOX): same semantics as API 27 */
  int (*stage_packet)(uint16_t mode_id, const uint8_t *bytes, uint16_t len);
  int (*poll_result)(uint32_t *generation, uint32_t *state, int32_t *result);
  int (*take_rx)(uint8_t *out, uint16_t cap, uint16_t *mode_id, unsigned *len);

  /* packet mailbox, provider side (FLUX_CAP_PACKET_PROVIDER) */
  int (*claim_packet)(uint16_t mode_id, uint32_t generation, uint8_t *out, uint16_t cap, unsigned *len);
  int (*complete_packet)(uint32_t generation, int32_t result);
  int (*publish_rx)(uint16_t mode_id, const uint8_t *bytes, uint16_t len);

  /* mode registry (FLUX_CAP_MODE_REGISTRY): read-only, same record as API 26 */
  int (*mode_info)(uint32_t index, void *out);

  /* raw RF (FLUX_CAP_RAW_RF): receive-only. Transmit registers are refused. */
  uint16_t (*fd_read)(uint8_t reg);
  int (*fd_write)(uint8_t reg, uint16_t value);

  /* shared decoders (pack-provided). Each returns FLUX_E_UNSUPPORTED when its
     capability is absent; the module then uses its built-in decoder. State is
     owned by the module, in its scratch memory. */
  int (*cw_feed)(void *state, uint32_t ms, int keyed);       /* FLUX_CAP_DECODE_CW */
  int (*cw_flush)(void *state, uint32_t ms);                 /* FLUX_CAP_DECODE_CW */
  uint16_t (*tone_sample)(uint16_t r68, uint16_t r69, uint16_t r6a); /* FLUX_CAP_DECODE_TONE: tenths of Hz, or DCS | flags; 0 none */
  int (*detect_init)(void *scan, void *mem, uint32_t bytes); /* FLUX_CAP_DETECT_SCAN */
  int (*detect_step)(void *scan);                            /* FLUX_CAP_DETECT_SCAN: 0 in progress, 1 done */

  /* CardLink FSK transport (FLUX_CAP_FSK_RX / FLUX_CAP_FSK_TX) */
  int (*fsk_rx_start)(uint32_t baud, uint16_t gain_cfg);
  int (*fsk_rx_ready)(void);
  int (*fsk_rx_read)(uint16_t *words, uint16_t max_words);
  void (*fsk_rx_stop)(void);
  int (*fsk_tx_frame)(const uint16_t *words, uint16_t word_count, uint32_t cfg);

  /* Card storage (FLUX_CAP_CARD_STORE) */
  int (*card_count)(void);
  int (*card_read_slot)(unsigned slot, uint8_t *dst, uint32_t cap, uint32_t *out_bytes);
  int (*card_store_record)(const uint8_t *record, uint32_t bytes);

  /* Row-streaming RGB565 panel blit (FLUX_CAP_RGB565_ROW) */
  int (*rgb565_row)(unsigned x, unsigned y, const uint16_t *pixels, unsigned width);
} flux_v1_t;

/* True when the target provides the service. Check it before each use. */
static inline int flux_has(const flux_v1_t *api, uint32_t cap) {
  return api != 0 && api->abi == FLUX_ABI && (api->caps & cap) != 0u;
}

/* Fallback rule: a module never fails because a pack is missing. Check the
   shared-decoder capability; if it is absent, run the module's own decoder. A
   built-in decoder may be lighter, but it must exist. */

/* Module entry points. The firmware calls the ones the module exports.
   FLUX_ENTRY_RUN and FLUX_ENTRY_ACTION exist on every target now. TICK needs
   FLUX_CAP_BACKGROUND and is not designed yet. EXIT restores hardware before
   a module leaves, so it runs even after a cancel. */
typedef int (*flux_run_fn)(const flux_v1_t *api);
typedef int (*flux_action_fn)(const flux_v1_t *api, uint8_t action);
typedef void (*flux_exit_fn)(const flux_v1_t *api);

/* Integration (menu entries, key bindings, settings pages, widgets) is declared
   in the module manifest, not here. The Catalog offers an integration only when
   the module declares it and the connected radio reports its capability. */

/* ---- Shim notes (firmware side, not part of this header) ----
 * The firmware builds a flux_v1_t for k6_api_t (levels 1-32) and for um_api_t.
 * Entries the old table lacks are set to a stub that returns FLUX_E_UNSUPPORTED.
 * Level 17 (cw_*, tone_decode) maps to the shared decoder entries; level 20 (the
 * EXPLORE engine) maps to detect_*. Sotto services (28-31), the workspace (32)
 * and the level-5 flash table are NOT in this table yet (open question). */

#endif
