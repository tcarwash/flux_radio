#!/usr/bin/env python3
"""Opt-in on-radio Inbox using the resident API27 C notification queue.

Only patches an isolated generated Aura copy. No module ABI or KUL2 access
change; the native C copy/action functions are private to firmware.
"""
from pathlib import Path
import subprocess
import shutil

ROOT=Path(__file__).resolve().parents[1]

def one(s:str,old:str,new:str)->str:
    if s.count(old)!=1:raise ValueError(f"expected one anchor ({s.count(old)}): {old[:100]!r}")
    return s.replace(old,new,1)

def apply(work:Path, *, builder:bool=False):
    entry=work
    work=work.resolve()
    allowed=(work.name=="aura-native-inbox-copy-20261128" or
             (builder and entry.name=="aura-fd6818b-port" and
              entry.parent.name=="build"))
    if not allowed:
        raise ValueError('refusing non-isolated Aura host checkout; builder requires explicit switch')
    root=work/"src"
    def patch(relative, changes):
        file=root/relative
        s=file.read_text()
        for old,new in changes:
            if s.count(new)==1:continue  # exact idempotent replay
            if s.count(new)>1:raise ValueError('duplicate native inbox overlay')
            s=one(s,old,new)
        if s!=file.read_text():file.write_text(s)

    archive=work/"lib/libsotto_k6.a"
    assert archive.is_file() and (root/"ui/standby.rs").is_file()
    members=subprocess.check_output(['llvm-ar','t',str(archive)],text=True)
    if 'k6_shared_resident_probe.o' not in members:
        raise ValueError('single C-owned resident not linked')
    if 'K6_SHARED_VFO_BADGE_BEGIN' not in (root/"ui/standby.rs").read_text():
        raise ValueError('native unread marker missing')
    if 'k6_shared_resident' not in (root/"app/pager.rs").read_text():
        raise ValueError('API27 C-owned resident not selected')

    patch("app/mod.rs",[
      ("    AppMenu,\n",
       "    AppMenu,\n    // K6_NATIVE_INBOX_BEGIN\n    #[cfg(k6_native_inbox)]\n    Inbox,\n"),
      ("    launcher_index: usize,\n",
       "    launcher_index: usize,\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_index: u8,\n"),
      ("            launcher_index: 0,\n",
       "            launcher_index: 0,\n            #[cfg(k6_native_inbox)]\n            inbox_index: 0,\n")
    ])
    patch("app/launcher.rs",[
      ("    Settings,\n", "    Settings,\n    // K6_NATIVE_INBOX_BEGIN\n    #[cfg(k6_native_inbox)]\n    Inbox,\n"),
      ("    LauncherEntry::ChannelMgr,\n    #[cfg(not(k6_no_scan))]",
       "    LauncherEntry::ChannelMgr,\n    #[cfg(k6_native_inbox)]\n    LauncherEntry::Inbox,\n    #[cfg(not(k6_no_scan))]"),
      ("            LauncherEntry::Settings => \"SETTINGS\",",
       "            #[cfg(k6_native_inbox)]\n            LauncherEntry::Inbox => \"INBOX\",\n            LauncherEntry::Settings => \"SETTINGS\","),
      ("            LauncherEntry::Settings => true,",
       "            #[cfg(k6_native_inbox)]\n            LauncherEntry::Inbox => true,\n            LauncherEntry::Settings => true,"),
      ("            LauncherEntry::Settings => Mode::Settings,",
       "            #[cfg(k6_native_inbox)]\n            LauncherEntry::Inbox => Mode::Inbox,\n            LauncherEntry::Settings => Mode::Settings,")
    ])
    patch("app/keys.rs",[
      ("        Mode::Settings => dispatch_settings(app, syst, ev),",
       "        // K6_NATIVE_INBOX_BEGIN\n        #[cfg(k6_native_inbox)]\n        Mode::Inbox => dispatch_inbox(app,ev),\n        Mode::Settings => dispatch_settings(app, syst, ev),"),
      ("                        LauncherEntry::Settings => settings_ops::enter(app),",
       "                        #[cfg(k6_native_inbox)]\n                        LauncherEntry::Inbox => {app.inbox_index=0;app.mode=Mode::Inbox;},\n                        LauncherEntry::Settings => settings_ops::enter(app),"),
      ("fn dispatch_settings(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
       '''#[cfg(k6_native_inbox)]
#[inline(never)]
fn dispatch_inbox(app:&mut App,ev:KeyEvent) {
    if !matches!(ev.kind,KeyEventKind::Single|KeyEventKind::Repeat) {return;}
    let count=crate::ui::native_inbox::status();
    let count=if count<0 {0} else {(count as u8).min(4)};
    match ev.key {
        KeyId::Exit if ev.kind==KeyEventKind::Single =>
            {app.mode=Mode::AppMenu;},
        KeyId::Up|KeyId::Down if count>0 => {
            if ev.key==KeyId::Up {
                app.inbox_index=if app.inbox_index==0 {count-1}
                    else {app.inbox_index.min(count-1)-1};
            } else {
                app.inbox_index=(app.inbox_index+1)%count;
            }
        }
        KeyId::Menu if ev.kind==KeyEventKind::Single && count>0 => {
            let _=crate::ui::native_inbox::local_action(app.inbox_index.min(count-1),1);
        }
        KeyId::Pound if ev.kind==KeyEventKind::Single && count>0 => {
            if crate::ui::native_inbox::local_action(app.inbox_index.min(count-1),4)
                && app.inbox_index>=count-1 {
                app.inbox_index=app.inbox_index.saturating_sub(1);
            }
        }
        _=>{}
    }
}

fn dispatch_settings(app: &mut App, syst: &mut SYST, ev: KeyEvent) {''')
    ])
    patch("ui/mod.rs",[
      ("mod launcher;\n",
       "mod launcher;\n// K6_NATIVE_INBOX_BEGIN\n#[cfg(k6_native_inbox)]\npub(crate) mod native_inbox;\n"),
      ("        app::Mode::Settings => draw_settings(display.as_draw_target(), &mut *app),",
       "        #[cfg(k6_native_inbox)]\n        app::Mode::Inbox => native_inbox::draw(display.as_draw_target(),&*app),\n        app::Mode::Settings => draw_settings(display.as_draw_target(), &mut *app),")
    ])
    shutil.copyfile(ROOT/"firmware/k6-aura/native-inbox.rs",root/"ui/native_inbox.rs")
    obj=work/"lib/k6_native_inbox_host.o"
    subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0',
       '-mthumb','-Oz','-ffreestanding','-fno-builtin',
       '-ffunction-sections','-fdata-sections','-I',str(ROOT/'c/k6/mod'),
       '-c',str(ROOT/'c/k6/mod/k6_native_inbox_host.c'),'-o',str(obj)],check=True)
    subprocess.run(['llvm-ar','r',str(archive),str(obj)],check=True)
    subprocess.run(['llvm-ar','s',str(archive)],check=True)
    print('native inbox opt-in overlay linked')

if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('copy',type=Path)
    apply(ap.parse_args().copy)
