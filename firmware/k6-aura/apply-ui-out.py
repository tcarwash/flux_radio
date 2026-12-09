#!/usr/bin/env python3
"""Use existing out::fmt for known supported UI formatting calls."""
from pathlib import Path
import re, sys
# Optional isolated root for host tests; normal builds use the generated tree.
src=Path(sys.argv[sys.argv.index('--root')+1]) if '--root' in sys.argv else Path(__file__).parent/'build/aura-fd6818b-port/src'
paths=[src/x for x in ('ui/standby.rs','ui/boot.rs','ui/designer.rs','ui/fm.rs','app/chanmgr.rs','app/settings_ops.rs','app/input.rs')]
# Distinct macro invocation marker, so earlier source-anchor patches see their old inputs.
if '--restore' in sys.argv:
    for p in paths:
        if p.exists():p.write_text(p.read_text().replace('ui_out!(', 'write!(').replace('ui_buf_out!(', 'write!('))
    raise SystemExit(0)
p=src/'out.rs';s=p.read_text()
if '// Flux UI writer adapter' not in s:
    s+='''
// Flux UI writer adapter. out::fmt produces UTF-8 fragments; validate before
// sending to the fmt::Write interface, and propagate the first write failure.
pub struct UiSink<'a> { w: &'a mut dyn core::fmt::Write, result: core::fmt::Result }
impl Sink for UiSink<'_> {
    fn bytes(&mut self,b:&[u8]) {
        if self.result.is_ok() {
            self.result=match core::str::from_utf8(b) {
                Ok(s)=>self.w.write_str(s), Err(_)=>Err(core::fmt::Error),
            };
        }
    }
}
#[inline(never)]
pub fn ui_fmt(w:&mut dyn core::fmt::Write,f:&str,a:&[Arg])->core::fmt::Result {
    let mut sink=UiSink{w,result:Ok(())};
    fmt(&mut sink,f,a);
    sink.result
}
#[macro_export]
macro_rules! ui_out {
    ($w:expr, $f:literal $(, $a:expr)* $(,)?) => {{
        if false { let _=core::format_args!($f $(,$a)*); }
        $crate::out::ui_fmt($w,$f,&[$($crate::out::A::arg($a)),*])
    }};
}

#[macro_export]
macro_rules! ui_buf_out {
    ($w:expr, $f:literal $(, $a:expr)* $(,)?) => {{
        $crate::out!($w,$f $(,$a)*);
        Ok::<(),core::fmt::Error>(())
    }};
}
'''
    p.write_text(s)
# Restrict to audited UI files, sinks and format literals. TextBuf writes
# always succeed, even on truncation. No named args or string padding.
pattern=r'write!\(\s*(w|line|buf|chan_label|header|status)\s*,\s*"([^"\\]*)"'
formats={
    '{}', '{}.{:05}', '{}.{:04}', '{}.{}Hz', 'D{:03o}{}',
    '#{:02}', 'CH{:03}', 'OFF', 'NONE', 'Sure? MENU', '+ NEW', 'NEW',
    'FLUX {}', '{}KB FREE', '{:#06X}', "{}{}*{:02}.{:02}'",
    'M{}', 'VFO', '.', '-', 'M', '>', '{}dBm +{}', '{}dBm S{}',
    'ANI {}{}{}', '{:02}:{:02}', '{}.{:02}V', 'SLOT {}',
    '{}.{}', 'EMPTY', 'FM CH {:02}', 'FM VFO', 'SEEK...', 'RSSI {}',
}
for p in paths:
    s=p.read_text()
    def change(m):
        fmt=m[2]
        if fmt in formats:
            return m[0].replace('write!(', 'ui_out!(' if m[1]=='w' else 'ui_buf_out!(',1)
        return m[0]
    s=re.sub(pattern,change,s)
    p.write_text(s)
