#!/usr/bin/env python3
"""Compact ASCII display text for catalog builds with the ASCII font subset."""
from pathlib import Path
import sys,re
root=Path(__file__).parent/'build/aura-fd6818b-port/src'
names=('ui/mod.rs','ui/boot.rs','ui/list.rs','ui/standby.rs','ui/designer.rs','ui/pager.rs','app/chanmgr.rs','app/settings_ops.rs')
if '--restore' in sys.argv:
    for name in names:
        p=root/name
        if not p.exists(): continue
        s=p.read_text().replace('crate::out::display_text(', 'core::str::from_utf8(')
        s=re.sub(r'crate::out::display_width\((text|t)\)',r'\1.chars().count()',s)
        p.write_text(s)
    raise SystemExit(0)
p=root/'out.rs';s=p.read_text()
marker='// Flux ASCII text conversion'
if marker not in s:
    s += '''
// Flux ASCII text conversion. Preserve the full UTF-8 path outside subset
// builds. Never create a str from unchecked non-ASCII bytes.
#[inline(never)]
pub fn display_text(b: &[u8]) -> Result<&str, ()> {
    #[cfg(k6_font_subset)]
    {
        if b.iter().any(|&c| c >= 128) { return Err(()); }
        Ok(unsafe { core::str::from_utf8_unchecked(b) })
    }
    #[cfg(not(k6_font_subset))]
    { core::str::from_utf8(b).map_err(|_| ()) }
}
#[inline]
pub fn display_width(s: &str) -> usize {
    #[cfg(k6_font_subset)]
    { s.len() }
    #[cfg(not(k6_font_subset))]
    { s.chars().count() }
}
'''
    p.write_text(s)
# Preserve fallback strings and checked Result semantics. Only display/ASCII
# identifiers, not wire parsers, binary data, or module ABI fields.
for name in ('ui/mod.rs','ui/boot.rs','ui/list.rs','ui/standby.rs','ui/designer.rs','ui/pager.rs','app/chanmgr.rs','app/settings_ops.rs'):
    p=root/name;s=p.read_text()
    import re
    s=s.replace('core::str::from_utf8(', 'crate::out::display_text(')
    s=re.sub(r'\b(text|t)\.chars\(\)\.count\(\)',r'crate::out::display_width(\1)',s)
    p.write_text(s)
