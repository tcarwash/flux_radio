# Retire automatic DTMF ANI and contact calling from Flux K6 (2026-11-30)

## User decision

The user does not need the inherited automatic DTMF ANI identification
burst or per-contact selective calling. Ordinary DTMF for repeater control,
voice, CTCSS/DCS, and digital packet modes must remain.

## Scope of the implemented cut

- Remove `ANI-TX` and `CALL` settings entries and the now-empty `ANI`
  settings group from the on-radio menu.
- Remove the `CALL` field from the on-radio channel manager, and the
  Contacts-screen asterisk shortcut that selected a target for the next
  transmission.
- Remove the automatic PTT ANI sender, seven-symbol target-ID formation,
  and `Radio::send_ani`.
- Preserve `Radio::send_dtmf_digits` for explicit manual DTMF input.
  **Exactly three manually keyed digits now send as exactly three DTMF
  digits**, instead of being converted into a seven-digit ANI frame.
- Retain stored settings layout: byte 25 is reserved, **always written
  zero**, and old nonzero values are ignored. The module settings header
  uses `KM_SETTINGS_RESERVED_25`, not `KM_SETTINGS_ANI_TX`.
- Preserve the preexisting channel and VFO storage format (including
  legacy target fields), contact-table bytes, and all later offsets.
  Do not erase or migrate user data.
- The fixed native-settings-page field IDs 30 and 31 remain reserved;
  removing menu entries does not renumber other scalar fields.
- The generated-overlay cleanup is idempotent. `apply-action-beep.py`
  accepts an already-reduced 54-entry settings list on later builds.

This first phase intentionally **does not remove receiving/decoding an
incoming legacy DTMF ANI call or the contacts list/record editor**, both
of which still have distinct active code paths. Their removal is a
separate feature decision, not an assumed consequence of disabling
automatic ANI transmission.

## Measured four-pack size

Measured on the same local main build environment with Base + Designer
+ Scan + Data, native Inbox + TIM17, SURF arena, and module packaging.

| Configuration | MCU flash used | Free to 122,880 B |
| --- | ---: | ---: |
| Before ANI cut, API32 off | 121,380 B | 1,500 B |
| After ANI cut, API32 off | 120,808 B | 2,072 B |
| After ANI cut, API32 on | 121,936 B | 944 B |

**572 bytes saved in standard firmware.** The API32 combination now
passes the existing minimum 512-byte native Inbox reserve with TIM17
still enabled. However it remains below the desired 1.5 KiB+ free
application flash, and the existing experimental SPI workspace still
requires physical runtime, erase/interrupt and stack qualification.
The default is not changed in this commit.

## Test and safety scope

- Repeated patch application checked for idempotence.
- The full four-pack and API32-on four-pack builds succeeded.
- Host tests exercise automatic path removal, manual DTMF survival,
  fixed ABI field identities and legacy stored byte reservation.
- No radio flash, RF TX, external SPI writes, origin push, or changes
  to hardware protection services were performed.
