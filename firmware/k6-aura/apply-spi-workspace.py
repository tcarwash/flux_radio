#!/usr/bin/env python3
"""Append opt-in API32 SPI workspace; earlier ABI slots stay in order."""
from pathlib import Path
p=Path(__file__).resolve().parent/'build/aura-fd6818b-port/src/app/pager.rs'
s=p.read_text()
def once(old,new):
    global s
    if new in s:return
    if s.count(old)!=1:raise SystemExit(f'SPI workspace: missing/ambiguous anchor {old[:70]}')
    s=s.replace(old,new,1)
fields='''        #[cfg(k6_spi_workspace)]
        pub resource_open: unsafe extern "C" fn(u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub resource_read: unsafe extern "C" fn(u32,u32,*mut u8,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub fsk_async: unsafe extern "C" fn(u32,*const u16,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub mic_stream: unsafe extern "C" fn(u32,*mut u8,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub fsk4800_rx: unsafe extern "C" fn(u32,*mut u16,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub workspace_open: unsafe extern "C" fn(u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub workspace_read: unsafe extern "C" fn(u32,*mut u8,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub workspace_write: unsafe extern "C" fn(u32,*const u8,u32)->i32,
        #[cfg(k6_spi_workspace)]
        pub workspace_close: unsafe extern "C" fn(),'''
initializers='''    #[cfg(k6_spi_workspace)]
    resource_open: ws_no_resource_open,
    #[cfg(k6_spi_workspace)]
    resource_read: ws_no_resource_read,
    #[cfg(k6_spi_workspace)]
    fsk_async: ws_no_fsk_async,
    #[cfg(k6_spi_workspace)]
    mic_stream: ws_no_mic,
    #[cfg(k6_spi_workspace)]
    fsk4800_rx: ws_no_rx4800,
    #[cfg(k6_spi_workspace)]
    workspace_open: mod_workspace_open,
    #[cfg(k6_spi_workspace)]
    workspace_read: mod_workspace_read,
    #[cfg(k6_spi_workspace)]
    workspace_write: mod_workspace_write,
    #[cfg(k6_spi_workspace)]
    workspace_close: mod_workspace_close,'''
once('        pub publish_rx: unsafe extern "C" fn(u16, *const u8, u16) -> i32,',
     '        pub publish_rx: unsafe extern "C" fn(u16, *const u8, u16) -> i32,\n'+fields)
once('    publish_rx: mod_mb_publish_rx,',
     '    publish_rx: mod_mb_publish_rx,\n'+initializers)
once('level: if cfg!(k6_packet_mailbox) { 27 }',
     'level: if cfg!(k6_spi_workspace) { 32 } else if cfg!(k6_packet_mailbox) { 27 }')
once('fn run_module(app: &mut App, syst: &mut SYST) {',
     '''fn run_module(app: &mut App, syst: &mut SYST) {
    #[cfg(k6_spi_workspace)]
    unsafe {
        WS_OPEN=false; WS_USED=false; WS_SIZE=0; WS_WRITTEN=0;
    }''')
once('    #[cfg(feature = "blowfang-host")]\n    unsafe { restore_module_page_buffer(); }',
     '''    #[cfg(k6_spi_workspace)]
    unsafe {mod_workspace_close();}
    #[cfg(feature = "blowfang-host")]
    unsafe { restore_module_page_buffer(); }''')
body=(p.parents[4]/'spi-workspace.rs.inc').read_text()
if '// SPIWS_API32_BEGIN' not in s:
    s+='\n'+body+'\n'
else:
    # Refresh just the checked power/PTT gate on persistent generated
    # checkouts, without dropping sibling overlays appended after API32.
    import re
    pattern=r'unsafe fn ws_allowed\(\) -> bool \{.*?\n\}'
    hit=re.search(pattern,s,re.S)
    refreshed=re.search(pattern,body,re.S)
    if not hit or not refreshed:
        raise SystemExit('SPI workspace: missing/ambiguous PTT protection')
    if s.count(hit.group())!=1:
        raise SystemExit('SPI workspace: duplicated PTT gate')
    s=s.replace(hit.group(),refreshed.group(),1)
p.write_text(s)
caps=p.parent.parent/"cps/mod.rs"
c=caps.read_text()
import re
pattern=r"(    let mut d = \[b'K', b'6', b'C', b'P', 2, \d+, )27(, 0, 0, 0, 0, 0, 0, 0, 0, 0\];)"
replacement=r"\g<1>if cfg!(k6_spi_workspace) {32} else {27}\g<2>"
if "if cfg!(k6_spi_workspace) {32} else {27}" not in c:
    c,n=re.subn(pattern,replacement,c)
    if n!=1:raise SystemExit(f"SPI workspace: expected one cable CAPS initializer, got {n}")
    caps.write_text(c)
print('Applied experimental gated API32 SPI workspace')
