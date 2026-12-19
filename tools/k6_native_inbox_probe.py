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

HEADROOM_MARK = "#[inline(never)] // FLUX_INBOX_HEADROOM: keep key path out of caller\n"


def install_inbox_dispatch(s: str, old: str, new: str) -> str:
    """Keep the Inbox handler before the settings noinline marker.

    The size overlay adds HEADROOM_MARK before dispatch_settings. The old
    Inbox patch inserted a function *after* that marker, leaving the marker
    attached to Inbox and causing a second handler to be inserted on replay.
    Repair only the exact known duplicate (identical handler body), never an
    unexpected second implementation.
    """
    if not new.endswith(old) or s.count(old) != 1:
        raise ValueError("native Inbox settings dispatcher anchor changed")
    body = new[:-len(old)]
    copies = s.count("fn dispatch_inbox(app:&mut App, _syst: &mut SYST, ev:KeyEvent) {")
    if copies != s.count(body) or copies > 2:
        raise ValueError("partial or duplicated native Inbox dispatch body")
    if copies == 2:
        if s.count(HEADROOM_MARK + body) != 1:
            raise ValueError("unrecognized native Inbox duplicate layout")
        s = s.replace(HEADROOM_MARK + body, "", 1)
        copies = 1
    if copies == 1:
        # Earlier builds placed the size marker on Inbox itself rather
        # than dispatch_settings. Move it, without rewriting function code.
        # Check these more-specific layouts before a simple body+old match.
        for previous in (HEADROOM_MARK + body + HEADROOM_MARK + old,
                         HEADROOM_MARK + body + old):
            if s.count(previous) == 1:
                return s.replace(previous, body + HEADROOM_MARK + old, 1)
        if s.count(body + HEADROOM_MARK + old) == 1 or s.count(body + old) == 1:
            return s
        raise ValueError("partial native Inbox dispatch/headroom integration")
    if s.count(HEADROOM_MARK + old) == 1:
        return s.replace(HEADROOM_MARK + old, body + HEADROOM_MARK + old, 1)
    return one(s, old, new)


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
            if relative == "app/keys.rs" and old.startswith("fn dispatch_settings("):
                s = install_inbox_dispatch(s, old, new)
                continue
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
       "    launcher_index: usize,\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_index: u8,\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_reply_active: bool,\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_reply_mode: u16,\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_reply_to: [u8; 8],\n    #[cfg(k6_native_inbox)]\n    pub(crate) inbox_reply_edit: name_edit::NameEdit<16>,\n"),
      ("            launcher_index: 0,\n",
       "            launcher_index: 0,\n            #[cfg(k6_native_inbox)]\n            inbox_index: 0,\n            #[cfg(k6_native_inbox)]\n            inbox_reply_active: false,\n            #[cfg(k6_native_inbox)]\n            inbox_reply_mode: 0,\n            #[cfg(k6_native_inbox)]\n            inbox_reply_to: [0; 8],\n            #[cfg(k6_native_inbox)]\n            inbox_reply_edit: name_edit::NameEdit::blank(),\n")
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
    patch("app/keyfn.rs",[
      ("    ReverseSwap,\n",
       "    ReverseSwap,\n    #[cfg(k6_native_inbox)]\n    Inbox,\n"),
      ("            KeyFunction::ReverseSwap => \"REV SWAP\",\n",
       "            KeyFunction::ReverseSwap => \"REV SWAP\",\n            #[cfg(k6_native_inbox)]\n            KeyFunction::Inbox => \"INBOX\",\n"),
      ("        12 => KeyFunction::ReverseSwap,\n",
       "        12 => KeyFunction::ReverseSwap,\n        #[cfg(k6_native_inbox)]\n        13 => KeyFunction::Inbox,\n"),
      ("        KeyFunction::ReverseSwap => super::side_ops::reverse_swap(app, syst),\n",
       "        KeyFunction::ReverseSwap => super::side_ops::reverse_swap(app, syst),\n        #[cfg(k6_native_inbox)]\n        KeyFunction::Inbox => { app.inbox_index = 0; app.inbox_reply_active = false; app.mode = super::Mode::Inbox; },\n"),
    ])
    patch("app/pager.rs",[
      ("unsafe extern \"C\" fn mod_vfo_b_tune(hz: u32, mode: u8) -> i32 {\n",
       "#[cfg(k6_native_inbox)]\n#[inline(never)]\npub(super) fn vfo_b_tune_inner(app: &mut App, hz: u32, mode: u8) -> i32 {\n"),
      ("    let (app, _) = unsafe { mod_ctx() };\n    let side = &mut app.sides[1];\n    side.restore_vfo_from_backup();",
       "    let side = &mut app.sides[1];\n    side.restore_vfo_from_backup();"),
      ("    app.save_channel_state();\n    unsafe { write_volatile(addr_of_mut!(MOD_EXIT_TO_AURA), true) };\n    0\n}",
       "    app.save_channel_state();\n    0\n}\n\nunsafe extern \"C\" fn mod_vfo_b_tune(hz: u32, mode: u8) -> i32 {\n    let (app, _) = unsafe { mod_ctx() };\n    let rc = vfo_b_tune_inner(app, hz, mode);\n    if rc == 0 {\n        unsafe { write_volatile(addr_of_mut!(MOD_EXIT_TO_AURA), true) };\n    }\n    rc\n}"),
    ])
    patch("app/keys.rs",[
      ("        Mode::Settings => dispatch_settings(app, syst, ev),",
       "        // K6_NATIVE_INBOX_BEGIN\n        #[cfg(k6_native_inbox)]\n        Mode::Inbox => dispatch_inbox(app, syst, ev),\n        Mode::Settings => dispatch_settings(app, syst, ev),"),
      ("                        LauncherEntry::Settings => settings_ops::enter(app),",
       "                        #[cfg(k6_native_inbox)]\n                        LauncherEntry::Inbox => {app.inbox_index=0;app.inbox_reply_active=false;app.mode=Mode::Inbox;},\n                        LauncherEntry::Settings => settings_ops::enter(app),"),
      ("fn dispatch_settings(app: &mut App, syst: &mut SYST, ev: KeyEvent) {",
       '''#[cfg(k6_native_inbox)]
#[inline(never)]
fn dispatch_inbox(app:&mut App, _syst: &mut SYST, ev:KeyEvent) {
    if app.inbox_reply_active {
        if ev.kind == KeyEventKind::Single && ev.key == KeyId::Asterisk {
            #[cfg(all(k6_packet_mailbox, feature = "spilib"))]
            { app.inbox_reply_mode = super::pager::mb_pick_mode(app, app.inbox_reply_mode, true); }
            #[cfg(not(all(k6_packet_mailbox, feature = "spilib")))]
            { app.inbox_reply_mode = 0x0200 | ((app.inbox_reply_mode + 1) & 3); }
            return;
        }
        let action = aprs_text_event(&mut app.inbox_reply_edit, ev);
        if action == 1 {
            app.inbox_reply_active = false;
            #[cfg(all(k6_packet_mailbox, feature = "spilib"))]
            super::pager::mb_reply_send(app, _syst);
        } else if action == 2 {
            app.inbox_reply_active = false;
        }
        return;
    }
    let count=crate::ui::native_inbox::status();
    let count=if count<0 {0} else {(count as u8).min(4)};
    let sel=if count>0 {app.inbox_index.min(count-1)} else {0};
    if ev.kind==KeyEventKind::Long && ev.key==KeyId::Ab {
        let rx_hz = if count > 0 {
            crate::ui::native_inbox::notice_freq(sel)
        } else { 0 };
        let ok = rx_hz != 0 && super::pager::vfo_b_tune_inner(app, rx_hz, 0) == 0;
        if app.settings.action_beep {
            app.radio.play_action_beep(_syst, !ok);
        }
        if ok { app.mode = Mode::Standby; }
        return;
    }
    if !matches!(ev.kind,KeyEventKind::Single|KeyEventKind::Repeat) {return;}
    match ev.key {
        KeyId::Exit if ev.kind==KeyEventKind::Single =>
            {app.mode=Mode::AppMenu;},
        KeyId::Up|KeyId::Down if count>0 => {
            if ev.key==KeyId::Up {
                app.inbox_index=if app.inbox_index==0 {count-1}
                    else {sel-1};
            } else {
                app.inbox_index=(app.inbox_index+1)%count;
            }
        }
        KeyId::Digit0 | KeyId::Asterisk if ev.kind==KeyEventKind::Single => {
            let (mut mode, to)=if ev.key==KeyId::Asterisk && count>0 {
                crate::ui::native_inbox::reply_target(sel).unwrap_or((0x0201,[0;8]))
            } else {
                (0x0201,[0;8])
            };
            #[cfg(all(k6_packet_mailbox, feature = "spilib"))]
            { mode = super::pager::mb_pick_mode(app, mode, false); }
            app.inbox_reply_active=true;
            app.inbox_reply_mode=mode;
            app.inbox_reply_to=to;
            app.inbox_reply_edit.start([0;16]);
        }
        KeyId::Menu if ev.kind==KeyEventKind::Single && count>0 => {
            let _=crate::ui::native_inbox::local_action(sel,1);
        }
        KeyId::Pound if ev.kind==KeyEventKind::Single && count>0 => {
            if crate::ui::native_inbox::local_action(sel,4)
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
