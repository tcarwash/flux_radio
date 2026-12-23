#!/usr/bin/env python3
"""Research-only K6 Sotto voice catalog profile: preserve radio APIs, reclaim App RAM0.

This is ONLY for the alternate Blowfang-host bench image with the user's
original 27 module-library entries and their full 12-char names. Do NOT
enable for a normal user image or a build with native Inbox.

The 5 UI modules not required by the Sotto voice module (Settings,
ChannelMgr, Contacts, Satellite, SSTV) are deliberately inaccessible from
the launcher in this test configuration. Replace their in-App states with
zero-sized checked deref wrappers, trapping any accidental accesses instead
of allowing undefined aliasing or silent state corruption. Do not change
the radio settings struct, SPI flash layout, module buffer/stack, or API.
"""
from pathlib import Path

ROOT=Path(__file__).resolve().parent/'build/aura-fd6818b-port/src'

def patch(filename,old,new):
    p=ROOT/filename
    s=p.read_text()
    if new in s:return
    if s.count(old)!=1:
        raise SystemExit(f'Voice catalog RAM patch anchor missing/ambiguous in {filename}: {old[:120]}')
    p.write_text(s.replace(old,new,1))

# A _zero-sized_ wrapper for modes that the bench launcher can never enter.
# This is an explicit fault, not a fabricated dummy state that may be written.
patch('app/mod.rs',
    'pub struct App {',
    '''#[cfg(k6_sotto_voice_catalog_lab)]
pub struct DisabledVoiceBenchMode<T>(core::marker::PhantomData<T>);
#[cfg(k6_sotto_voice_catalog_lab)]
impl<T> DisabledVoiceBenchMode<T> {
    pub const fn new() -> Self { Self(core::marker::PhantomData) }
}
#[cfg(k6_sotto_voice_catalog_lab)]
impl<T> core::ops::Deref for DisabledVoiceBenchMode<T> {
    type Target = T;
    fn deref(&self) -> &T { panic!("disabled voice-bench UI accessed") }
}
#[cfg(k6_sotto_voice_catalog_lab)]
impl<T> core::ops::DerefMut for DisabledVoiceBenchMode<T> {
    fn deref_mut(&mut self) -> &mut T { panic!("disabled voice-bench UI accessed") }
}
pub struct App {''')

types={
 'settings_ui':'settings::SettingsUi',
 'chanmgr':'chanmgr::ChanMgrUi',
 'contacts':'contacts::ContactsUi',
 'satellite':'satellite::SatelliteUi',
 'sstv':'sstv::SstvUi',
 'scanqt':'scanqt::ScanQtState',
 'spectrum':'spectrum::SpectrumState',
}
for name,t in types.items():
    original=f'    {name}: {t},' if name!='sstv' else f'    pub {name}: {t},'
    visibility='pub ' if name=='sstv' else ''
    replacement=(f'    #[cfg(not(k6_sotto_voice_catalog_lab))]\n'
                 f'    {visibility}{name}: {t},\n'
                 f'    #[cfg(k6_sotto_voice_catalog_lab)]\n'
                 f'    {visibility}{name}: DisabledVoiceBenchMode<{t}>,')
    patch('app/mod.rs',original,replacement)

initializers={
 'settings_ui':'settings::SettingsUi::new()',
 'chanmgr':'chanmgr::ChanMgrUi::new()',
 'contacts':'contacts::ContactsUi::new()',
 'satellite':'satellite::SatelliteUi::new()',
 'scanqt':'scanqt::ScanQtState::new()',
 'spectrum':'spectrum::SpectrumState::new(default_cfg.freq_hz)',
}
for name,ctor in initializers.items():
    patch('app/mod.rs',f'            {name}: {ctor},',
          f'            #[cfg(not(k6_sotto_voice_catalog_lab))]\n'
          f'            {name}: {ctor},\n'
          f'            #[cfg(k6_sotto_voice_catalog_lab)]\n'
          f'            {name}: DisabledVoiceBenchMode::new(),')
patch('app/mod.rs',
      '''            sstv: sstv::SstvUi {
                has_image: has_sstv_image,
                ..sstv::SstvUi::new()
            },''',
      '''            #[cfg(not(k6_sotto_voice_catalog_lab))]
            sstv: sstv::SstvUi {
                has_image: has_sstv_image,
                ..sstv::SstvUi::new()
            },
            #[cfg(k6_sotto_voice_catalog_lab)]
            sstv: DisabledVoiceBenchMode::new(),''')

# The satellite record array and Doppler model are also unreachable in
# Catalog-only Blowfang-host. Remove only their App resident storage; never
# alter the packed satellite SPI record format or general firmware profile.
patch('app/mod.rs',
      '        let sats = [None; MAX_SATELLITES];',
      '''        #[cfg(not(k6_sotto_voice_catalog_lab))]
        let sats = [None; MAX_SATELLITES];''')
patch('app/mod.rs',
      '    sats: [Option<flash_map::SatRecord>; MAX_SATELLITES],',
      '''    #[cfg(not(k6_sotto_voice_catalog_lab))]
    sats: [Option<flash_map::SatRecord>; MAX_SATELLITES],
    #[cfg(k6_sotto_voice_catalog_lab)]
    sats: DisabledVoiceBenchMode<[Option<flash_map::SatRecord>; MAX_SATELLITES]>,''')
patch('app/mod.rs',
      '    pub(crate) doppler: Option<doppler::DopplerState>,',
      '''    #[cfg(not(k6_sotto_voice_catalog_lab))]
    pub(crate) doppler: Option<doppler::DopplerState>,
    #[cfg(k6_sotto_voice_catalog_lab)]
    pub(crate) doppler: DisabledVoiceBenchMode<Option<doppler::DopplerState>>,''')
patch('app/mod.rs',
      '            sats,\n            doppler: None,',
      '''            #[cfg(not(k6_sotto_voice_catalog_lab))]
            sats,
            #[cfg(k6_sotto_voice_catalog_lab)]
            sats: DisabledVoiceBenchMode::new(),
            #[cfg(not(k6_sotto_voice_catalog_lab))]
            doppler: None,
            #[cfg(k6_sotto_voice_catalog_lab)]
            doppler: DisabledVoiceBenchMode::new(),''')
patch('app/mod.rs',
      '        if let Some(ref doppler) = self.doppler {',
      '''        #[cfg(not(k6_sotto_voice_catalog_lab))]
        if let Some(ref doppler) = self.doppler {
            let doppler_hz = doppler::doppler_update(doppler, self.wall_secs);
            self.satellite.current_doppler_hz = doppler_hz;
            let rx_freq = self.satellite.active_rx_freq_hz;
            let wide = self.satellite.tracking_wide;
            satellite::tracking::tracking_update_rx(&mut self.radio, syst, rx_freq, doppler_hz, wide);
        }
        #[cfg(k6_sotto_voice_catalog_lab)]
        if let Some(ref doppler) = *self.doppler {''')
# These accessors remain callable on other build targets but trap if the
# unavailable state is accessed. They are unreachable in Catalog-only.
patch('app/satellite/keys.rs',
      '        app.doppler = Some(doppler_state);',
      '''        #[cfg(not(k6_sotto_voice_catalog_lab))]
        { app.doppler = Some(doppler_state); }
        #[cfg(k6_sotto_voice_catalog_lab)]
        { *app.doppler = Some(doppler_state); }''')
patch('app/satellite/keys.rs',
      '                    app.doppler = None;',
      '''                    #[cfg(not(k6_sotto_voice_catalog_lab))]
                    { app.doppler = None; }
                    #[cfg(k6_sotto_voice_catalog_lab)]
                    { *app.doppler = None; }''')

# The reachable Blowfang-host launcher has *exactly* the catalog
# entry. Disabling Settings and Channels would be unacceptable to user
# builds, so cfg is mandatory and these remain unchanged normally.
patch('app/launcher.rs',
      '''#[cfg(feature = "blowfang-host")]
pub const LAUNCHER_ITEMS: &[LauncherEntry] = &[''',
      '''#[cfg(all(feature = "blowfang-host",k6_sotto_voice_catalog_lab))]
pub const LAUNCHER_ITEMS: &[LauncherEntry] = &[LauncherEntry::Blowfang];
#[cfg(all(feature = "blowfang-host",not(k6_sotto_voice_catalog_lab)))]
pub const LAUNCHER_ITEMS: &[LauncherEntry] = &[''')

# Unconditional 10ms main-loop UI editor timeouts must be disabled:
# accessing a nonexistent Settings/ChannelMgr field now traps.
for call in ('poll_chanmgr_name_timeout','poll_aprs_call_timeout',
             'poll_aprs_dev_name_timeout','poll_aprs_comment_timeout',
             'poll_contacts_name_timeout'):
    patch('main.rs',f'        app.{call}();',
          f'        #[cfg(not(k6_sotto_voice_catalog_lab))]\n'
          f'        app.{call}();')

# Both unreachable mode enter() implementations directly assign a value
# to App fields; switching the fields to explicit fail-closed wrappers makes
# those assignments type-invalid. Keep them compiling with a deref in the
# experiment only, so a future accidental entry traps rather than running.
patch('app/scanqt.rs',
      '    app.scanqt = ScanQtState::new();',
      '''    #[cfg(not(k6_sotto_voice_catalog_lab))]
    { app.scanqt = ScanQtState::new(); }
    #[cfg(k6_sotto_voice_catalog_lab)]
    { *app.scanqt = ScanQtState::new(); }''')
patch('app/spectrum.rs',
      '    app.spectrum = SpectrumState::new(centre_hz);',
      '''    #[cfg(not(k6_sotto_voice_catalog_lab))]
    { app.spectrum = SpectrumState::new(centre_hz); }
    #[cfg(k6_sotto_voice_catalog_lab)]
    { *app.spectrum = SpectrumState::new(centre_hz); }''')

# The full catalog (all slots + untruncated 12-character labels) is kept
# in protected RAM0, so key labels never require SPI inside callbacks.
patch('app/pager.rs',
      'static mut MENU: Menu = Menu {',
      '''#[cfg_attr(k6_sotto_voice_catalog_lab,link_section=".ram0")]
static mut MENU: Menu = Menu {''')
# Action aliases are also used on RX and after module exit: preserve all 32.
# The unreachable SSTV editor is still typechecked. The zero-sized wrapper
# changes temporary borrow behavior; snapshot editor fields locally first,
# preserving normal editor method semantics if a later profile reuses it.
for editor in ('cq_m1','cq_m2','qso_dx_call','qso_m1','qso_m2'):
    patch('app/sstv/keys.rs',
          f'app.sstv.{editor}.start(app.sstv.{editor}.buf);',
          f'let prev=app.sstv.{editor}.buf; app.sstv.{editor}.start(prev);')

patch('app/pager.rs','static mut ACTION_IDS: [u8;32] = [0;32];',
      '''#[cfg_attr(k6_sotto_voice_catalog_lab,link_section=".ram0")]
static mut ACTION_IDS: [u8; 32] = [0; 32];''')

# The boot cable-mode handoff stores two pointers (8B). The glyph cache
# uses only a NOR pointer and a CRC (8B). Both are zero-initialized and
# remain writable; move them out of main stack territory without dropping
# the controls or fabricating shared scratch lifetimes.
patch('cps/mod.rs',
      '    static mut ARGS: CableSessionArgs = CableSessionArgs {',
      '''    #[cfg_attr(k6_sotto_voice_catalog_lab,link_section=".ram0")]
    static mut ARGS: CableSessionArgs = CableSessionArgs {''')
for name,declaration in (
      ('NOR','static mut NOR: *mut NorFlash<\'static> = core::ptr::null_mut();'),
      ('CRC','static mut CRC: u32 = 0;')):
    patch('ui/glyph.rs',declaration,
          '#[cfg_attr(k6_sotto_voice_catalog_lab,link_section=".ram0")]' + chr(10) + declaration)

# The host PCM-meter's 44B base64 result must remain readable after the
# module returns. This buffer is zero-filled and is deliberately shifted
# into RAM0 only for the Catalog lab, never on the default user image.
patch('cps/live.rs',
      '#[cfg_attr(all(k6_sotto_ram0_state,not(k6_sotto_voice_ram_lab)), link_section=".ram0")]',
      '#[cfg_attr(any(all(k6_sotto_ram0_state,not(k6_sotto_voice_ram_lab)),k6_sotto_voice_catalog_lab), link_section=".ram0")]')

print('Sotto voice catalog lab: disabled five unreachable App UIs; retained full catalog, action IDs, module stack, mailbox')
