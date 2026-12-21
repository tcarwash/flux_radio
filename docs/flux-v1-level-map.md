# Flux v1 level map: k6_api_t (levels 1-32) to flux_v1_t

Status: draft, 2026-12-19. Read-only mapping against `c/common/flux_mod_v1.h` (e93175c6).
Nothing in the firmware changes. Sources: `c/k6/k6_mod.h` (82 function pointers) and the
v1 draft.

## Mapped (v1 has the same service)

| k6_api_t entry (level) | v1 entry | Note |
| --- | --- | --- |
| say (1) | say | |
| ms (2) | ms | |
| delay_us (2) | delay_us | |
| tune (2) | tune | |
| rx_hz (2) | rx_hz | |
| fd_read, fd_write (2) | fd_read, fd_write | RAW_RF capability; transmit registers still refused |
| tx_on, tx_off, tx_pa (3) | tx_on, tx_off, tx_pa | firmware keeps PTT, band lock, watchdog |
| key_down (1) | key_held | key_held is the single-key form; v1 adds key_event |
| key_poll (4) | key_held | same cheap check |
| cancel_poll (25) | cancel_requested | |
| lcd_text (6) | screen_text | v1 takes a role, not a colour |
| lcd_bar (6) | screen_bar | |
| lcd_wf (6) | screen_wf | |
| lcd_flush (6) | screen_flush | |
| clock_set, clock_get (8) | clock_set, clock_get | |
| settings_read (15) | settings_read | 212 bytes, same layout |
| action_chirp (22) | beep | v1 kinds: FLUX_BEEP_SUCCESS, FLUX_BEEP_UNAVAILABLE |
| cw_feed, cw_flush (17) | cw_feed, cw_flush | shared decoder, pack-provided, FLUX_CAP_DECODE_CW |
| tone_decode (17) | tone_sample | shared decoder, FLUX_CAP_DECODE_TONE |
| explore_xs_init, explore_xs_step (20) | detect_init, detect_step | shared engine, FLUX_CAP_DETECT_SCAN; only 2 of 6 explore_* calls |
| mode_info (26) | mode_info | v1 leaves the record type open (void *) |
| stage_packet, poll_result, take_rx (27) | same | TNC side |
| claim_packet, complete_packet, publish_rx (27) | same | provider side |

## Not in v1 yet (gaps to decide)

| k6_api_t entry (level) | Used by | Why it matters |
| --- | --- | --- |
| led (7) | many modules, the RX LED | v1 has the HW_PWM_LED capability bit but no entry |
| lcd_glyphs (9) | surf | custom glyphs; v1 has no glyph call |
| scratch (1) | every module that needs RAM | the module arena. Needed for memory and for the arena-size work |
| cal_read, cal_write (4) | calibration | v1 has no calibration entry; store_* is per module only |
| fl_read, fl_prog, fl_erase (5) | repeater table | flash table, no v1 entry |
| fsk_rx_start, fsk_rx_ready, fsk_rx_read, fsk_rx_stop (10) | rffskrx and FSK receive | FSK_RAW capability exists, no entries |
| fsk_tx_send (11), afsk_tx_send (13) | rffsktx and AFSK | no entries |
| fsk_configured (24), fsk_async (29), fsk4800_rx (31) | Sotto, FSK | no entries |
| kiss_mode, serial_read, serial_write (14) | KISS serial | SERIAL_KISS capability exists, no entries |
| cw_init, cw_call (17) | cw modules | v1 has feed/flush but no init or callsign |
| tone_start, tone_step, tone_stop (18) | sub-audio scan | v1 has tone_sample only |
| explore_xs_defaults, explore_xs_close, explore_xs_resume, explore_ex_* (20) | EXPLORE | v1 has detect_init and detect_step only |
| lcd_explore_header, lcd_explore_frame (19, 21) | EXPLORE screen | UI helpers; may move into the pack |
| vfo_b_tune (16) | SURF | VFO B; no v1 entry |
| aprs_position_set (23) | aprs | writes a setting; v1 has settings_write, but the key is not defined |
| card_store (12) | card deck | no entry |
| resource_open, resource_read (28) | Sotto resources | no entry |
| mic_stream (30) | Sotto mic | no entry |
| workspace_open, workspace_read, workspace_write, workspace_close (32) | SPI workspace | no entry |

## Added in v1 (no k6_api_t equivalent)

key_event, disp_info, screen_text (role), beep, tone, speaker, store_read, store_write,
settings_write, inbox_post, notify, and the capability header (caps, build_id).

## Dropped on purpose

- **ticks**: v1 uses ms only. Its 16-bit wrap is handled inside the firmware.

## Decisions this map needs

1. `scratch`: keep it in v1 as the arena lease, or make the arena a v1 service? (Ties to the arena-first decision.)
2. Calibration and flash-table entries: expose them, or keep them firmware-only?
3. Sotto, FSK and KISS entries: which pack owns them?

## Memory constraints that shape placement (added Dec 19)

Sources: `docs/upstream-iq-serial-backport.md`, `docs/k6-sotto-half-duplex-design-20261124.md`,
`docs/k6-api27-modem-irq-and-flash-profile-20261128.md`, `docs/flux-k6-fourpack-checkpoint-20261211.md`.

- **Module arena:** 11,776 B, fixed. The Base+Scan+Designer+Data checkpoint shows RAM0 spare of
  about 396 B and a stack reservation of 5,468 B. Module code and state share the arena.
- **IQ capture (Data pack):** GP0 DMA into an 8 KiB circular ring, interrupt-driven UART TX
  with eight framed buffers in IQ mode and explicit drop counting, packed 6-bit mode. The
  ring is a firmware service. A module must never own the DMA ring.
- **Sotto (own pack):** encoder and decoder share one exclusive scratch arena because they never
  run together. Flash overrun history is recorded (a 3,348 B overrun in one build), so Sotto
  code size is a real constraint.
- **API27 mailbox:** one resident 976 B block, one RX ring. The mailbox belongs in the resident
  firmware, not in a module.
- **FSK and KISS (Data pack):** the Flux KISS TNC and raw FSK RX use the mailbox and the RX ring,
  so they stay firmware services. v1 exposes them as entries, not as modules' own buffers.

### Placement rules this implies

1. A decoder that runs in the arena (scan pack, sotto) can be a system-bank page, because pages
   run one at a time in the arena. That is only safe while its scratch fits beside the module arena.
2. A decoder that needs DMA, a ring or ISR-driven buffers stays in MCU flash as a firmware service.
   Pages cannot own those.
3. The Sotto encoder/decoder is a candidate for a page. Its flash cost goes to the system bank,
   not base flash, which is the flash-budget question the history points to.
4. Any v1 entry that hands out a ring or buffer must return a copy or a published record, never a
   pointer into the DMA ring.

## Placement decisions from Tyler (Dec 19)

- **APRS is on-device in base.** Its entries (AFSK TX/RX and position settings) stay in base.
- **The KISS TNC is a shared Data-pack service.** It takes a mode option for each compatible modem,
  not just APRS. v1 needs a mode-select entry for it, and that entry belongs to Data.
- **Sotto is its own pack.** Its entries (encoder, decoder, resources, mic) are gated by the Sotto
  capability.
- **FSK and KISS stay firmware services** (Data pack), per the memory rules above.

## Decisions (Tyler, Dec 19 evening)

1. **`scratch` is a v1 service** (the arena lease). Yes.
2. **Calibration and flash-table entries stay firmware-only.** Modules do not get them.
3. **Key map and storage.** Per-module storage is 1 KiB, yes. The UV-21 keypad differs. Bring-up
   wiring (`radios/uv21/bringup/board.h`): 5 driven columns (PB0, PB4, PB9, PB10, PB11) by 4 read
   rows (PC13, PC14, PF6, PB14), which is 20 matrix keys, plus direct side keys via `KEY_DIRECT`
   (definition not found yet). The K6 layout is 5 driven rows by 4 read columns (PB0, PB4, PB10,
   PB11, PB9 driven; PC13, PC14, PF6, PB14 read), plus side keys, with 22 named ids. Tyler reports
   the UV-21 is missing at least one key. v1 keeps the K6 id list, and any id a target lacks reports
   no event. The exact missing key still needs confirming.

## UV-21 key confirmation (Tyler, Dec 19 20:49)

UV-21 has UP, DOWN and SELECT, and it has no BAND key. The K6 has BAND. So:

- `FLUX_KEY_BAND` reports no event on UV-21, and modules must not depend on it.
- `FLUX_KEY_UP` and `FLUX_KEY_DOWN` map to the UV-21's UP and DOWN.
- SELECT is assumed to be the K6's MENU. This is not yet confirmed.

## UV-21 key names from bring-up (board.h, key round 2)

Matrix names, by column: `VFO/MR, CENTER, A/B` (PB0), `1 4 UP 7` (PB4), `* 0 EXIT #` (PB9),
`2 5 DOWN 8` (PB10), `3 6 MENU 9` (PB11). Side keys: `SIDE TOP, SIDE BOT, SIDE MID`.

- **SELECT is CENTER** on UV-21 (PB0). It is separate from MENU. v1 adds `FLUX_KEY_SELECT`.
- **MENU** exists on both targets.
- **Side keys:** UV-21 has three (`SIDE3` added in v1) and the K6 has two.
- **No BAND key** on UV-21 (confirmed by Tyler).
- Earlier ids are unchanged. `FLUX_KEY_SELECT` and `FLUX_KEY_SIDE3` are appended.

## Per-module storage (store_read / store_write), K6 design

Status: namespace reserved (192..223); firmware not written yet.

- v1 contract (c/common/flux_mod_v1.h): one record per module, at most
  FLUX_STORE_MAX (1024) bytes, read and write by byte offset. Capability
  FLUX_CAP_STORE. Missing support returns FLUX_E_UNSUPPORTED.
- Storage: KUL2 user store (c/k6/user_store.h, ku_put / ku_lookup / ku_remove).
  Object IDs 192..223 (0xC0..0xDF) are reserved in c/k6/user_object_ids.h and
  tools/k6_user_object_ids.py (`KU_OBJECT_MODULE_STORE_BASE = 192u`,
  `KU_OBJECT_MODULE_STORE_COUNT = 32u`). ID 32 is avoided because the bench K6
  holds a leftover 345 B K6T v9 theme there from the 2026-12-11 extended-ID
  checkpoint (f958b65c); tools/k6_install.py and tools/k6_store.py currently
  label any ID >= 32 as `protected Internal object` / `System record`.
  IDs 192..223 are verified empty across all 10 SPI backups on tyler-ldesktop
  and stay clear of Dec 11 emulator test IDs (32, 100, 253, 254),
  KU_OBJECT_INBOX (240), and KU_OBJECT_MEM_GROUPS (241).
- Mapping: object id = KU_OBJECT_MODULE_STORE_BASE (192) + library slot (0..31).
  Because 192..223 is 0xC0..0xDF, `id & 0xE0 == 0xC0` identifies a module-store
  object and `id & 0x1F` gives its slot. The record belongs to the module
  installed in that slot; removing the module removes its record. Known
  trade-off: if a module moves slots, its record is not carried over. Keying
  by module ID instead is possible but needs a lookup table; this can change
  later without changing the v1 contract.
- Collision and capacity guards: refuse unknown pre-existing data at
  192 + slot instead of overwriting it. Because `ku_put()` allocates in 4 KiB
  sectors, each 1024 B record uses one sector (32 full records = 128 KiB of
  the 516,096 B KUL2 bank). Update tools/k6_install.py and tools/k6_store.py
  when level 34 lands so IDs 192..223 report as module-store records.
- ABI: a new K6 level (34) appends store_read/store_write to k6_api_t, after
  key_identity. Level 33 and earlier stay as they are. Level 34 implementation
  follows the level-33 pattern: the fixed-layout padding is not needed for
  this step, because key_identity is already the last field.
- Host check: a unit test for offset/length bounds (0..1024, no overflow) and
  collision guards, with ku_* stubbed.
