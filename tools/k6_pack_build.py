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
from k6_feature_packs import DEFAULT, for_target, resolve, THEMES, DEFAULT_THEME, validate_theme, TX_PROFILES, DEFAULT_TX_PROFILE, validate_tx_profile
import k6_install
from k6_module_resources import check_fit, manifest_match
from k6_flash_policy import assess, flash_bytes
from k6_pack_policy import POLICY, validate, gate_environment, storage_environment
from k6_build_lock import exclusive_build
from k6_capability_receipt import write as write_receipt
from k6_build_identity import image_build_id


# Modules whose tables belong to one radio chip: extra compiler flags for each target
MODULE_CFLAGS = {('fd6818', 'ssb_usb'): ['-DSL_TABLES="ssb_usb_tables_4819.h"']}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inbox_enabled(plan, *, no_inbox=False, iq=False):
    """Every standard Base pack includes Inbox; special profiles opt out."""
    if no_inbox:
        return False
    if iq or 'sotto' in plan['packs'] or 'ota' in plan['packs']:
        raise ValueError('native Inbox is the Base default but experimental IQ, Sotto and OTA profiles remain incompatible; explicitly use --no-inbox')
    return True


def surf_arena_enabled(plan):
    """Only the Scan pack needs the bounded extra 1024 bytes for SURF."""
    return 'scan' in plan['packs']


def surf_scratch_bytes(arena_bytes, module_code_bytes):
    """Scratch after SURF's code/envelope and the firmware LCD callback stack."""
    if type(arena_bytes) is not int or type(module_code_bytes) is not int:
        raise ValueError('SURF arena and code sizes must be integers')
    if arena_bytes not in (11776, 12800) or module_code_bytes <= 0:
        raise ValueError('Unqualified SURF arena/code size')
    return arena_bytes - (16 + module_code_bytes + 8) - 1040


def validate_surf_pack_arena(layout, modules, output):
    """Refuse a pack that compiles but can only return -4 when SURF runs."""
    surf = next((module for module in modules if module['name'] == 'surf'), None)
    if surf is None:
        return
    code_bytes = (output / surf['path']).stat().st_size
    scratch = surf_scratch_bytes(layout['arena_bytes'], code_bytes)
    if scratch < 1836:  # Clang sizeof(sf_t) for production c/k6/mod/surf.c
        raise ValueError(f'SURF cannot launch: {scratch} B scratch < 1836 B sf_t')


def build_sotto(folder):
    """The Sotto module's code is generated from the pinned Sotto sources, so its bundle is made here."""
    import k6_sotto_module
    from modem import k6mod
    code, _ = k6_sotto_module.build_voice()
    built = folder / 'built.bin'
    built.write_bytes(code)
    k6_install.cmd_module_bundle(SimpleNamespace(source=str(built), id='org.blowfang.k6.sotto_voice', output=str(folder),
        level=k6mod.source_level(str(ROOT / 'c/k6/mod/sotto_voice.c'))), log=lambda *_: None)
    built.unlink()


def library_data(output):
    """The Sotto module's tables: data objects with library slots of their own."""
    import k6_sotto_module
    rows = []
    for slot, blob in k6_sotto_module.tables():
        path = output / 'modules/sotto_voice' / f'tables-{slot}.bin'
        path.write_bytes(blob)
        rows.append({'name': f'SOTTO TABLES {len(rows) + 1}', 'slot': slot, 'path': path.relative_to(output).as_posix(),
                     'sha256': digest(path), 'bytes': len(blob)})
    return rows


def assemble(plan, output, firmware, *, module_builder=None, verified_firmware=False, theme_name='', system_page=None, packed=False, system_pages=(), native_inbox=None):
    """Stage a deterministic lockfile and module bundles from a prebuilt firmware image."""
    output = Path(output)
    firmware = Path(firmware)
    if not firmware.is_file():
        raise ValueError(f'firmware image missing: {firmware}')
    output.mkdir(parents=True, exist_ok=True)
    dest = output / 'firmware.bin'
    if firmware.resolve() != dest.resolve():
        shutil.copyfile(firmware, dest)
    modules = []
    for name in plan['modules']:
        source = ROOT / 'c/k6/mod' / f'{name}.c'
        if not source.is_file():
            raise ValueError(f'module source missing: {source}')
        folder = output / 'modules' / name
        folder.mkdir(parents=True, exist_ok=True)
        if module_builder:
            module_builder(name, source, folder)
        elif name == 'sotto_voice':
            build_sotto(folder)
        else:
            k6_install.cmd_module_bundle(SimpleNamespace(source=str(source),
                id=f'org.blowfang.k6.{name}', level=None, output=str(folder),
                cflags=MODULE_CFLAGS.get((plan['target'], name), [])), log=lambda *_: None)
        manifest = json.loads((folder / 'manifest.json').read_text())
        module_file = folder / manifest['library'][0]['file']
        if manifest['library'][0]['level'] > 24:
            raise ValueError(f'module {name} requires unsupported API level {manifest["library"][0]["level"]}')
        req = manifest_match(manifest['library'][0], module_file.read_bytes())
        modules.append({'name': name, 'id': manifest['library'][0]['id'],
                        'api_level': manifest['library'][0]['level'],
                        **({'resources': req} if req is not None else {}),
                        'path': module_file.relative_to(output).as_posix(), 'sha256': digest(module_file),
                        'manifest_sha256': digest(folder / 'manifest.json')})
    lock = {'format': 1, 'target': plan['target'], 'theme': plan.get('theme', DEFAULT_THEME),
            'tx_profile': plan.get('tx_profile', DEFAULT_TX_PROFILE), 'packs': plan['packs'],
            'cargo_features': plan['cargo_features'], 'capabilities': plan['capabilities'],
            'firmware': {'path': 'firmware.bin', 'sha256': digest(dest), 'bytes': dest.stat().st_size,
                         'capabilities_verified': verified_firmware},
            'modules': modules, 'install': {'automatic': False,
                'note': 'The guided flash-and-install action installs bundled modules, the named theme, and startup artwork after reboot when included. OTA packs require a key; cable-only packs use CRC32 integrity.'}}
    if 'sotto_voice' in plan['modules'] and not module_builder:
        lock['library_data'] = library_data(output)
    if native_inbox is not None:
        if not isinstance(native_inbox, bool):
            raise ValueError('native Inbox build profile must be a boolean')
        lock['native_inbox'] = native_inbox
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
    p.add_argument('--output', type=Path, help='default: packs/ in the target\'s firmware output folder')
    p.add_argument('--spec', type=Path, default=DEFAULT)
    p.add_argument('--skip-firmware-build', action='store_true', help='use an existing firmware image')
    p.add_argument('--firmware', type=Path, help='required with --skip-firmware-build')
    p.add_argument('--allow-unverified-firmware', action='store_true',
                   help='explicitly allow staging a prebuilt image without verifying capabilities')
    p.add_argument('--theme', type=validate_theme, default=DEFAULT_THEME, metavar="THEME")
    p.add_argument('--iq', action=argparse.BooleanOptionalAction, default=False, help='opt-in serial IQ with live module install/run retained; exclusive cable capture')
    p.add_argument('--no-inbox', action='store_true',
                   help='explicit compatibility opt-out: remove native Inbox from Base and the build capability receipt')
    p.add_argument('--theme-name', default='', help='optional display name carried by the theme package')
    p.add_argument('--tx-profile', type=validate_tx_profile, choices=TX_PROFILES, default=DEFAULT_TX_PROFILE)
    p.add_argument('--target', default=None, help='hardware target ID or alias (default k6-fd6818b)')
    args = p.parse_args()
    try:
        from k6_targets import check_packs_for_target
        target_id, _ = check_packs_for_target(args.target, args.packs)
        if target_id not in ('k6-fd6818b', 'k6-fd6818'):
            raise ValueError(f'k6_pack_build builds K6 firmware only, not {target_id}')
        chip = target_id.removeprefix('k6-')
        out_base = ROOT / f'firmware/k6-aura/out-{chip}'
        args.output = args.output or out_base / 'packs'
        spec = json.loads(args.spec.read_text())
        policy = json.loads(POLICY.read_text())
        validate(spec, policy)
        plan = for_target(resolve(spec, args.packs, args.theme, args.tx_profile), chip)
        native_inbox = inbox_enabled(plan, no_inbox=args.no_inbox, iq=args.iq)
        if args.skip_firmware_build:
            if args.iq:p.error('IQ requires a fresh build')
            if args.no_inbox:p.error('--no-inbox requires a fresh build; prebuilt capability sets are unverified')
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
            env['K6_IMAGE_NAME'] = f'flux-{chip}-pack'
            env.update(gate_environment(plan, policy))
            env.update(storage_environment(plan,iq=args.iq))
            # SURF's full 1836-byte UI state cannot fit the old 11776-byte
            # module arena after the 1040-byte host LCD callback stack.
            env['K6_SURF_ARENA'] = '1' if surf_arena_enabled(plan) else '0'
            # The Inbox is a standard on-radio Base screen, not an attested
            # *module* capability. Record it as a separate build profile.
            env['K6_NATIVE_INBOX'] = '1' if native_inbox else '0'
            if args.no_inbox:
                env['K6_INBOX_TIM17_PWM'] = '0'
            # Preserve ASCII glyphs while avoiding 2,040 bytes of unused Latin-1.
            # The font decision should not depend on the Data feature pack.
            env['K6_FONT_SUBSET'] = '1'
            if "data" in plan["packs"]:
                full_combo = {"scan", "designer", "data"}.issubset(plan["packs"])
                env.update(
                    K6_CONFIG_FSK="0" if full_combo else "1",
                    K6_LEAN_TXDOG="1",
                    K6_NATIVE_FM="0",
                    K6_RASTER_BOOT="0" if full_combo else "1",
                    K6_MEM_CATEGORIES="0" if full_combo else "1",
                )
                if full_combo:
                    env["K6_INBOX_TIM17_PWM"] = "0"
            if chip == 'fd6818':
                env['K6_ORANGE_FSK'] = '1' if 'data' in plan['packs'] else '0'
                if 'data' in plan['packs']:
                    env.setdefault('K6_ORANGE_FSK_TX', '1')
            # Overlays are not all idempotent on a reused generated Aura tree;
            # rebuild it from the pinned revision unless explicitly disabled.
            env.setdefault('K6_AURA_RESET_GENERATED', '1')
            with exclusive_build():
                subprocess.run(['sh', str(ROOT / 'firmware/k6-aura/build-target.sh'), '--target', target_id],
                               cwd=ROOT, env=env, check=True)
                image = out_base / f'flux-{chip}-pack.bin'
                size_file = out_base / 'size.txt'
                budget = assess(flash_bytes(size_file.read_text()), plan['packs'])
                if not budget['pass']:
                    raise ValueError(f'firmware exceeds {budget["policy"]}: {budget["used"]} > {budget["limit"]}')
                image_build_id(image.read_bytes())  # new linked builds must carry an ID
                lock = assemble(plan, args.output, image, verified_firmware=False, theme_name=args.theme_name, system_page=image.parent/'channel-system.bin' if env.get('K6_CHANNEL_PAGE')=='1' else None, packed=env.get('K6_USER_STORE')=='1',system_pages=[image.parent/n for n,gate in [('iq-system.bin','K6_IQ_PAGE'),('settings-system.bin','K6_SETTINGS_PAGE')] if env.get(gate)=='1'], native_inbox=native_inbox)
                linked_layout = json.loads((image.parent / 'ram0-layout.json').read_text())
                if surf_arena_enabled(plan):
                    validate_surf_pack_arena(linked_layout, lock['modules'], args.output)
                for module in lock['modules']:
                    if 'resources' in module:
                        check_fit(module['resources'], (args.output / module['path']).stat().st_size,
                                  linked_layout['arena_bytes'], automatic=True,
                                  api_level=32 if env.get('K6_SPI_WORKSPACE') == '1' else 27)
                if args.iq:lock['optional_services']=['serial-iq']
                lock['flash_budget'] = budget
                (args.output / 'pack.lock.json').write_text(json.dumps(lock, indent=2) + '\n')
                write_receipt(args.output / 'firmware.receipt.json', args.output / 'firmware.bin', plan, {**gate_environment(plan, policy),**storage_environment(plan,iq=args.iq),'K6_NATIVE_INBOX':env['K6_NATIVE_INBOX']})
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
