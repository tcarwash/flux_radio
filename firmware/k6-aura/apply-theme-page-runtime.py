#!/usr/bin/env python3
"""Research-only Designer parser page, exact existing upload/publisher boundary."""
from pathlib import Path
here=Path(__file__).resolve().parent;root=here/'build/aura-fd6818b-port/src'
p=root/'app/mod.rs';s=p.read_text();assert 'mod theme_page_runtime;' not in s;p.write_text(s+'\n#[cfg(k6_theme_page)]\npub(crate) mod theme_page_runtime;\n#[cfg(k6_theme_page)]\nmod theme_stage_copy;\n')
(root/'app/theme_page_runtime.rs').write_text((here/'theme-page-runtime.rs').read_text())
(root/'app/theme_stage_copy.rs').write_text((here/'theme-stage-copy.rs').read_text())
p=root/'ui/designer.rs';s=p.read_text();a='''theme_reader::open(&mut |off,dst|u32::from(off)+dst.len() as u32<=len &&
            app.designer_read(base+u32::from(off),dst))''';assert s.count(a)==1;s=s.replace(a,'''if !crate::app::pager::foreground_page_allowed(app){return None;}
        unsafe{crate::app::theme_page_runtime::open(&mut app.storage_mut().norflash,base,len)}''')
a='let theme=theme_reader::open(&mut |off,dst| u32::from(off)+dst.len() as u32<=len && storage.norflash.read_bytes_checked(base+u32::from(off),dst));';assert s.count(a)==1;s=s.replace(a,'let theme=unsafe{crate::app::theme_page_runtime::open(&mut storage.norflash,base,len)};');p.write_text(s)
p=root/'app/pager.rs';s=p.read_text().replace('pub(super) fn foreground_page_allowed','pub(crate) fn foreground_page_allowed');a='''let Some((base,_))=library_location(&mut app.storage.norflash,slot as u32) else{return -2;};
    if crate::ui::theme_reader::open(&mut |off,dst|{
        app.storage.norflash.read_bytes_checked(base+u32::from(off),dst)
    }).is_none(){return -2;}''';assert s.count(a)==1;s=s.replace(a,'''let Some((base,len))=library_location(&mut app.storage.norflash,slot as u32) else{return -2;};
    if unsafe{super::theme_page_runtime::open(&mut app.storage.norflash,base,len)}.is_none(){return -2;}''');a=s.index('    let data=unsafe{core::slice::from_raw_parts(arena::base().add(16),bytes)};',s.index('fn cable_install_theme('));b=s.index('    #[cfg(k6_user_store)] {return packed_theme(app,slot,Some(data));}',a);s=s[:a]+'''    // Only reached from the existing verified cable KM_READY dispatch.
    if !unsafe{super::theme_page_runtime::stage_validate(&mut app.storage.norflash,bytes,slot)}{return -2;}
    let data=unsafe{core::slice::from_raw_parts(arena::base().add(16),bytes)};
'''+s[b:];p.write_text(s)
# Keep the source parser for host tests and page builds, but ensure no resident
# copy is accidentally linked in the experiment. Legacy no-KUL2 branch unused.
p=root/'ui/theme_reader.rs';s=p.read_text();a='#[inline(never)]\npub fn open(';assert s.count(a)==1;s=s.replace(a,'#[cfg(not(k6_theme_page))]\n'+a);p.write_text(s)
