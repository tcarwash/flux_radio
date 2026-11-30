"""Source guard for the compact, opt-in native Inbox UI renderer."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'firmware/k6-aura/native-inbox.rs'


def test_single_renderer_preserves_inbox_labels_positions_and_draw_order():
    source = SOURCE.read_text()
    assert source.count('fn put_line<D>') == 1
    assert '#[inline(never)]\nfn put_line<D>' in source
    assert source.count('Text::new(') == 1
    assert 'Text::new(label, Point::new(x, y), style).draw(lcd).ok();' in source
    assert 'MonoTextStyle::new(&FONT_6X10, BinaryColor::On)' in source
    assert 'lcd.fill_solid(&Rectangle::new(Point::new(0,0),Size::new(128,64))' in source
    calls = re.findall(r'put_line\(lcd,\s*(.*?),\s*(\d+),\s*(\d+)\);', source, re.S)
    assert calls == [
        ('"INBOX UNAVAILABLE"', '1', '10'),
        ('"EXIT: BACK"', '1', '60'),
        ('unsafe{core::str::from_utf8_unchecked(&header)}', '1', '10'),
        ('"NO NOTIFICATIONS"', '1', '30'),
        ('label', '1', '20'),
        ('call', '78', '20'),
        ('unsafe{core::str::from_utf8_unchecked(&n.text[..first])}', '1', '31'),
        ('unsafe{core::str::from_utf8_unchecked(&n.text[first..len])}', '1', '42'),
        ('"NEW"', '103', '42'),
        ('"BAD NOTICE"', '1', '30'),
        ('"MENU ACK   # DELETE"', '1', '52'),
        ('"UP/DN   EXIT BACK"', '1', '62'),
    ]


def test_inbox_still_uses_privileged_c_notice_validation_and_local_actions():
    source = SOURCE.read_text()
    assert 'k6_inbox_copy(u32::from(chosen),snapshot.as_mut_ptr())' in source
    assert 'k6_inbox_local_action(notice.sequence, requested)' in source
    assert 'if requested != 1 && requested != 4' in source
    assert 'if unsafe{k6_inbox_copy(u32::from(chosen),snapshot.as_mut_ptr())} == 0' in source
