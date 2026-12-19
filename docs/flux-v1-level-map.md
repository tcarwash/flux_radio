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
