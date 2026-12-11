#!/usr/bin/env python3
"""Build a K6 capability pack and lock its module artifacts; never writes to radio."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from k6_feature_packs import DEFAULT, resolve, THEMES, DEFAULT_THEME, validate_theme, TX_PROFILES, DEFAULT_TX_PROFILE, validate_tx_profile
import k6_install
from k6_flash_policy import assess, flash_bytes
from k6_pack_policy import POLICY, validate, gate_environment, storage_environment, iq_supported
from k6_build_lock import exclusive_build
from k6_capability_receipt import write as write_receipt
from k6_build_identity import image_build_id
from k6_size_profiles import (validate as validate_size_profile, receipt_gates as size_profile_receipt_gates, build_environment as size_profile_build_environment)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_catalog_modules(plan, output, *, module_builder=None, max_module_api=24, resident_scan=False):
    """Stable module IDs; select resident SURF only for explicitly qualified research."""
    output = Path(output)
    if resident_scan and (plan['target'] != 'fd6818b' or plan['packs'] not in (['base','scan','designer'],['base','scan','designer','data']) or max_module_api != 34):
        raise ValueError('resident catalog requires exact FD6818B API34 research profile')
    modules = []
    for name in plan['modules']:
        source_name = 'surf_scan' if resident_scan and name == 'surf' else name
        source = ROOT / 'c/k6/mod' / f'{source_name}.c'
        if not source.is_file():
            raise ValueError(f'module source missing: {source}')
        folder = output / 'modules' / name
        folder.mkdir(parents=True, exist_ok=True)
        if module_builder:
            module_builder(name, source, folder)
        else:
            k6_install.cmd_module_bundle(SimpleNamespace(source=str(source),
                id=f'org.blowfang.k6.{name}', level=None, output=str(folder)), log=lambda *_: None)
        manifest = json.loads((folder / 'manifest.json').read_text())
        module_file = folder / manifest['library'][0]['file']
        if manifest['library'][0]['level'] > max_module_api:
            raise ValueError(f'module {name} requires unsupported API level {manifest["library"][0]["level"]}')
        if resident_scan and name == 'surf' and manifest['library'][0]['level'] != 34:
            raise ValueError('resident SURF requires API34')
        modules.append({'name': name, 'id': manifest['library'][0]['id'],
                        'api_level': manifest['library'][0]['level'],
                        'path': module_file.relative_to(output).as_posix(), 'sha256': digest(module_file),
                        'manifest_sha256': digest(folder / 'manifest.json')})
        if resident_scan:
            modules[-1].update(source=source.relative_to(ROOT).as_posix(), source_sha256=digest(source))
    return modules


def assemble(plan, output, firmware, *, module_builder=None, verified_firmware=False, theme_name='', system_page=None, packed=False, system_pages=(), size_profile=None, max_module_api=24):
    """Stage a deterministic lockfile and module bundles from a prebuilt firmware image."""
    output = Path(output)
    firmware = Path(firmware)
    if not firmware.is_file():
        raise ValueError(f'firmware image missing: {firmware}')
    output.mkdir(parents=True, exist_ok=True)
    dest = output / 'firmware.bin'
    if firmware.resolve() != dest.resolve():
        shutil.copyfile(firmware, dest)
    modules = build_catalog_modules(plan, output, module_builder=module_builder,
                                    max_module_api=max_module_api)
    lock = {'format': 1, 'target': plan['target'], 'theme': plan.get('theme', DEFAULT_THEME),
            'tx_profile': plan.get('tx_profile', DEFAULT_TX_PROFILE), 'packs': plan['packs'],
            'cargo_features': plan['cargo_features'], 'capabilities': plan['capabilities'],
            'firmware': {'path': 'firmware.bin', 'sha256': digest(dest), 'bytes': dest.stat().st_size,
                         'capabilities_verified': verified_firmware},
            'modules': modules, 'install': {'automatic': False,
                'note': 'The guided flash-and-install action installs bundled modules, the named theme, and startup artwork after reboot when included. OTA packs require a key; cable-only packs use CRC32 integrity.'}}
    if size_profile is not None:
        lock['size_profile'] = size_profile
    pages=([system_page] if system_page is not None else [])+list(system_pages)
    if packed or pages:
        lock['storage']={'format':2,'system_pages':[]}
    if pages:
        from k6_system_install import pack as pack_system
        pack_system(dest.read_bytes(),[Path(p).read_bytes() for p in pages],8192)
        for page in pages:
            page=Path(page);target=output/page.name
            if page.resolve()!=target.resolve():shutil.copyfile(page,target)
            lock['storage']['system_pages'].append({'path':target.name,'sha256':digest(target),'bytes':target.stat().st_size})
    if 'designer' in plan['packs']:
        from k6_theme_package import pack, display_name
        theme_path = output / 'theme.fluxtheme'
        shown_name=display_name(theme_name)
        theme_path.write_bytes(pack(plan.get('theme', DEFAULT_THEME), shown_name))
        lock['theme_package'] = {'path': theme_path.name, 'sha256': digest(theme_path),
                                 'bytes': theme_path.stat().st_size, 'name': shown_name,
                                 'install': 'guided flash-and-install places it in an automatically selected empty library slot; standalone install is also available'}
        splash_source = Path(os.environ.get('K6_FLUX_ART_DIR', ROOT / 'flux-art-kit/flux-arrays')) / 'splash.bin'
        splash_path = output / 'boot-splash.bin'
        artwork = splash_source.read_bytes()
        if len(artwork) != 1024:
            raise ValueError('full-screen boot artwork must be exactly 1024 bytes')
        splash_path.write_bytes(artwork)
        lock['boot_splash'] = {'path': splash_path.name, 'sha256': digest(splash_path),
                               'bytes': 1024, 'install': 'guided flash-and-install writes it with an existing bitmap backup; standalone install is also available'}
    (output / 'pack.lock.json').write_text(json.dumps(lock, indent=2) + '\n')
    return lock


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('packs', nargs='+')
    p.add_argument('--output', type=Path, default=ROOT / 'firmware/k6-aura/out-fd6818b/packs')
    p.add_argument('--spec', type=Path, default=DEFAULT)
    p.add_argument('--skip-firmware-build', action='store_true', help='use an existing firmware image')
    p.add_argument('--firmware', type=Path, help='required with --skip-firmware-build')
    p.add_argument('--allow-unverified-firmware', action='store_true',
                   help='explicitly allow staging a prebuilt image without verifying capabilities')
    p.add_argument('--theme', type=validate_theme, default=DEFAULT_THEME, metavar="THEME")
    p.add_argument('--iq', action=argparse.BooleanOptionalAction, default=None, help='serial IQ (default on for compatible Base profiles)')
    p.add_argument('--theme-name', default='', help='optional display name carried by the theme package')
    p.add_argument('--tx-profile', type=validate_tx_profile, choices=TX_PROFILES, default=DEFAULT_TX_PROFILE)
    p.add_argument('--size-profile', help='select an exact, measured K6 release size profile')
    args = p.parse_args()
    try:
        spec = json.loads(args.spec.read_text())
        policy = json.loads(POLICY.read_text())
        validate(spec, policy)
        plan = resolve(spec, args.packs, args.theme, args.tx_profile)
        if args.iq is None:
            args.iq = False if args.size_profile else not args.skip_firmware_build and iq_supported(plan)
        profile = validate_size_profile(args.size_profile, plan, iq=args.iq, theme=args.theme, tx_profile=args.tx_profile)
        if profile is None:
            if os.environ.get('K6_SHARED_SETTINGS') == '1' or os.environ.get('K6_SETTINGS_FIELD_TABLE') == '1' or os.environ.get('K6_SHARED_EDITORS') == '1' or os.environ.get('K6_SHARED_SETTINGS_VIEW') == '1':
                p.error('Shared settings is link-test-only until parity and acceptance are implemented')
            if os.environ.get('K6_LIVE_SYSTEM_RESEARCH') == '1' or os.environ.get('K6_SCAN_FFT_PAGE') == '1' or os.environ.get('K6_FOREGROUND_PAGES') == '1' or os.environ.get('K6_SURF_DRAW_PAGE') == '1' or os.environ.get('K6_THEME_PAGE') == '1':
                p.error('FFT system page is link-test-only until provisioning and acceptance are implemented')
            if os.environ.get('K6_SCAN_DSP') == '1':
                p.error('Scan DSP is link-test-only until API34 pack/catalog admission is implemented')
            if os.environ.get('K6_COMPACT_UI') == '1' or os.environ.get('K6_C_LTO','0') != '0':
                p.error('Compact UI/C LTO is link-test-only until size-profile catalog receipts are implemented')
        else:
            if args.skip_firmware_build:
                p.error('named size profiles require a fresh linked build')
            if args.theme_name:
                p.error('named size profiles do not accept a custom Designer display name')
        if args.skip_firmware_build:
            if args.iq:p.error('IQ requires a fresh build')
            if args.theme != DEFAULT_THEME:
                p.error('non-default themes require a fresh firmware build')
            if args.firmware is None:
                p.error('--firmware is required with --skip-firmware-build')
            if not args.allow_unverified_firmware:
                p.error('prebuilt firmware capability set is unverified; pass --allow-unverified-firmware to stage only')
            image = args.firmware
        else:
            env = os.environ.copy()
            env.pop('K6_MOD_KEY_FILE', None)
            env['K6_AURA_FEATURES'] = ','.join(plan['cargo_features'])
            env['K6_THEME'] = DEFAULT_THEME if 'designer' in plan['packs'] else plan['theme']
            env['K6_TX_PROFILE'] = plan['tx_profile']
            env.pop('K6_DESIGNER_TEST_SLOT', None)
            env['K6_IMAGE_NAME'] = 'flux-fd6818b-pack'
            env.update(gate_environment(plan, policy))
            env.update(storage_environment(plan,iq=args.iq))
            if profile is not None:
                env = size_profile_build_environment(env, profile, plan['cargo_features'])
            if "data" in plan["packs"]:
                env.update(K6_CONFIG_FSK="1", K6_LEAN_TXDOG="1", K6_NATIVE_FM="0",
                           K6_FONT_SUBSET="1", K6_RASTER_BOOT="1")
            with exclusive_build():
                subprocess.run(['sh', str(ROOT / 'firmware/k6-aura/build-fd6818b.sh')],
                               cwd=ROOT, env=env, check=True)
                image = ROOT / 'firmware/k6-aura/out-fd6818b/flux-fd6818b-pack.bin'
                size_file = ROOT / 'firmware/k6-aura/out-fd6818b/size.txt'
                budget = assess(flash_bytes(size_file.read_text()), plan['packs'],
                                total=profile['flash_limit_bytes'] if profile else 122880)
                if not budget['pass']:
                    raise ValueError(f'firmware exceeds {budget["policy"]}: {budget["used"]} > {budget["limit"]}')
                image_build_id(image.read_bytes())  # new linked builds must carry an ID
                lock = assemble(plan, args.output, image, verified_firmware=False, theme_name=args.theme_name, system_page=image.parent/'channel-system.bin' if env.get('K6_CHANNEL_PAGE')=='1' else None, packed=env.get('K6_USER_STORE')=='1',system_pages=[image.parent/n for n,gate in [('iq-system.bin','K6_IQ_PAGE'),('settings-system.bin','K6_SETTINGS_PAGE')] if env.get(gate)=='1'],size_profile=profile['id'] if profile else None,max_module_api=profile['module_api_max'] if profile else 24)
                if args.iq:lock['optional_services']=['serial-iq']
                lock['flash_budget'] = budget
                (args.output / 'pack.lock.json').write_text(json.dumps(lock, indent=2) + '\n')
                receipt_environment = size_profile_receipt_gates() if profile else {**gate_environment(plan, policy),**storage_environment(plan,iq=args.iq)}
                write_receipt(args.output / 'firmware.receipt.json', args.output / 'firmware.bin', plan, receipt_environment)
            image = None
        if args.skip_firmware_build:
            (args.output / 'firmware.receipt.json').unlink(missing_ok=True)
            lock = assemble(plan, args.output, image, verified_firmware=False, theme_name=args.theme_name)
        print(json.dumps({'lockfile': str(args.output / 'pack.lock.json'),
                          'firmware_bytes': lock['firmware']['bytes'],
                          'modules': [m['name'] for m in lock['modules']],
                          'automatic_install': False}, indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError, k6_install.InstallError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
