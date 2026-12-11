"""Drop superseded API19 header renderer; keep table offsets for shared modules."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/'src/app/pager.rs'
s=p.read_text()
a=s.index('const EXPLORE_EYES:')
b=s.index('unsafe extern "C" fn mod_lcd_explore_frame(',a)
assert s[a:b].count('fn mod_lcd_explore_header(')==1
s=s[:a]+'''// Retired API19 slot. Current modules use lcd_explore_frame.
unsafe extern "C" fn mod_lcd_explore_header(_band:*const u8,_found:u32,_gaze:i32) {}

'''+s[b:]
p.write_text(s)
