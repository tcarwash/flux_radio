#!/usr/bin/env python3
"""Use a small bitmap text renderer on catalog images, with unchanged fonts."""
from pathlib import Path
import sys,re
here=Path(__file__).parent
ui=here/'build/aura-fd6818b-port/src/ui'
if '--restore' in sys.argv:
    for p in ui.glob('*.rs'):
        s=p.read_text()
        s=re.sub(r'(?m)^( *)#\[cfg\(not\(k6_font_subset\)\)\]\n\1use embedded_graphics::text::Text;\n\1#\[cfg\(k6_font_subset\)\]\n\1use crate::ui::compact_text::Text;',r'\1use embedded_graphics::text::Text;',s)
        p.write_text(s)
    raise SystemExit(0)
p=ui/'mod.rs';s=p.read_text()
decl='#[cfg(k6_font_subset)]\nmod compact_text;\n'
if decl not in s:p.write_text(s+'\n'+decl)
(ui/'compact_text.rs').write_bytes((here/'compact-text.rs').read_bytes())
for p in ui.glob('*.rs'):
    s=p.read_text()
    # New() only; existing calls use transparent MonoTextStyle::new and ignore
    # the returned position. Keep ordinary full-font images on their old path.
    import re
    s=re.sub(r'(?m)^( *)(use embedded_graphics::text::Text;)$',lambda m:m[1]+'#[cfg(not(k6_font_subset))]\n'+m[1]+m[2]+'\n'+m[1]+'#[cfg(k6_font_subset)]\n'+m[1]+'use crate::ui::compact_text::Text;',s) if 'use crate::ui::compact_text::Text;' not in s else s
    p.write_text(s)
