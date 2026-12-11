"""Configurable FSK is the sole frame transport in the experimental four-pack."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/'src/app/pager.rs';s=p.read_text()
for name,args,result,body in (
 ('mod_fsk_rx_start','','i32','-1'),
 ('mod_fsk_rx_ready','','i32','0'),
 ('mod_fsk_rx_read','_words:*mut u16','i32','-1'),
 ('mod_fsk_tx_send','_words:*const u16','i32','-1'),
):
 a=s.index('#[cfg(not(k6_no_fsk_rx))]\nunsafe extern "C" fn '+name+'(')
 b=s.index('\n}',a)+2
 s=s[:a]+f'#[cfg(not(k6_no_fsk_rx))]\nunsafe extern "C" fn {name}({args})->{result} {{{body}}}'+s[b:]
p.write_text(s)
