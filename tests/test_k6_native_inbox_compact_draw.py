"""Native Inbox EXPLORE-style list and safe typed metadata contracts."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"firmware/k6-aura/native-inbox.rs"
HOST_C=ROOT/"c/k6/mod/k6_native_inbox_host.c"

def test_inverted_list_card_reuses_compact_glyph_and_full_message_preview():
    source=SOURCE.read_text()
    assert 'Size::new(128,11)' in source     # EXPLORE-like inverted header
    assert 'Size::new(128, 7)' in source      # selected row highlight
    assert 'Size::new(128,6)' in source      # inverted local-key footer
    assert 'heading(lcd, if app.inbox_reply_active { "REPLY" } else { "INBOX" }' in source
    assert 'FONT_4X6.baseline' in source and 'MonoTextStyle::new(&FONT_4X6, ink)' in source
    assert 'for i in 0..count { draw_item(lcd, i, selected); }' in source
    assert 'let selected = app.inbox_index.min(count.saturating_sub(1));' in source
    assert 'n.text[..usize::from(n.length).min(24)]' in source
    assert 'b"0 NEW * RPY MENU ACK # DEL"' in source
    assert 'b"0-9 MSG * MODE MENU SEND"' in source
    assert 'b"NO NOTIFICATIONS"' in source
    # One C-owned notice at a time, no cached/racy Rust notification queue.
    assert 'k6_inbox_copy(u32::from(index), record.as_mut_ptr())' in source
    assert 'static mut' not in source

def test_system_radio_modem_identity_and_unknown_mode_are_never_inferred():
    s=SOURCE.read_text()
    hc=HOST_C.read_text()
    for item in ('b" SYS  "', 'b" SYS! "', 'b" MODEM"', 'b" RADIO"',
                 'b"FROM "', 'b"UNKNOWN"', 'b"LOCAL SYSTEM"', 'b"VIA "'):
        assert item in s
    assert "fallback[0] = b'0';" in s and "fallback[1] = b'x';" in s
    assert 'k6_mode_label(id)' in s
    for label in ('"APRS-1200"', '"LOOPBACK"', '"FSK-1200"', '"PIGFSK"', '"MFSK-16"'):
        assert label in hc
    assert 'if notice.kind == 4' in s and 'caller(&notice)' in s
    assert 'if n.kind == 4 || n.kind == 3' in s
    assert 'mode_name(n.source, &mut unknown)' in s
    assert 'if len == 0 { fallback }' in s and 'cstr_or(&n.callsign, b"UNKNOWN")' in s
    # Menu does only local ACK or dismiss; no OPEN/RECHECK/TX actions added.
    assert 'k6_inbox_local_action(notice.sequence, requested)' in s
    assert 'if requested != 1 && requested != 4' in s
    for forbidden in ('k6sn_publish(', 'spi_write(', 'tx_on(', 'km_run(', 'std::'):
        assert forbidden not in s
