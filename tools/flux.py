#!/usr/bin/env python3
"""Explicit Flux target selection; never flashes hardware."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import flux_uv21_reference as uv21
import flux_uv21_catalog as uv21_catalog
import flux_module_portable as portable_modules
import flux_module_coverage as module_coverage
import flux_k6_fd6818 as k6_original
import flux_k6_fd6818_full as k6_full
from k6_target_packs import describe as describe_k6_packs

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "radios/profiles/targets.json"


def targets():
    data = json.loads(TARGETS.read_text())
    if data["schema"] != 1:
        raise ValueError("unsupported target manifest schema")
    result = {}
    for target in data["targets"]:
        name = target["id"]
        if name in result:
            raise ValueError(f"duplicate hardware target {name}")
        result[name] = target
    return result


def build_target(name):
    target = targets()[name]
    if target["status"] != "supported" or target["builder"] != "k6-packs":
        raise ValueError(f"{name} is {target['status']}: {target['note']}")
    # Do not let registry changes silently redirect a K6 pack to another board.
    if name != "k6-fd6818b" or target["pack_target"] != "fd6818b":
        raise ValueError("unrecognized K6 builder/board pairing")
    return target


def linked_sizes(path):
    """Read the K6 ELF section report, excluding debug and nonallocated data."""
    sections = {}
    for line in Path(path).read_text().splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[0].startswith("."):
            if fields[0] in sections:
                raise ValueError(f"duplicate ELF section {fields[0]}")
            sections[fields[0]] = int(fields[1])
    required = {".vector_table", ".text", ".rodata", ".data", ".bss"}
    if not required <= sections.keys() or any(n < 0 for n in sections.values()):
        raise ValueError("incomplete or invalid K6 linked size report")
    flash = sum(sections.get(s, 0) for s in
                (".vector_table", ".text", ".rodata", ".gnu.sgstubs", ".k6_id", ".data"))
    ram = sum(sections.get(s, 0) for s in (".data", ".bss", ".uninit", ".ram0"))
    if flash <= 0:
        raise ValueError("invalid empty firmware")
    return {"flash_bytes": flash, "static_ram_bytes": ram}


def compare_sizes(target, baseline, candidate, *, flash_growth=0, ram_growth=0, min_free=512):
    if min(flash_growth, ram_growth, min_free) < 0:
        raise ValueError("size budgets must be nonnegative")
    before, after = linked_sizes(baseline), linked_sizes(candidate)
    delta = {k: after[k] - before[k] for k in before}
    free = target["flash_limit_bytes"] - after["flash_bytes"]
    return {"target": target["id"], "before": before, "after": after,
            "delta": delta, "flash_free_bytes": free,
            "limits": {"flash_growth": flash_growth, "ram_growth": ram_growth,
                       "min_free": min_free},
            "pass": free >= min_free and delta["flash_bytes"] <= flash_growth
                    and delta["static_ram_bytes"] <= ram_growth}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="verb", required=True)
    sub.add_parser("targets", help="list hardware targets and their evidence/status")
    coverage=sub.add_parser("module-coverage",
        help="audit all K6 modules and user catalog for UV-21 eligibility")
    coverage.add_argument("--target", choices=["uv21-v006","uv21"],default="uv21-v006")
    coverage.add_argument("--format",choices=["summary","json","markdown"],default="summary")
    show = sub.add_parser("target", help="describe one target")
    show.add_argument("target", choices=targets())
    for verb in ("plan", "build"):
        cmd = sub.add_parser(verb, help=f"{verb} feature packs for a specific hardware target")
        cmd.add_argument("--target", required=True, choices=targets())
        cmd.add_argument("packs", nargs="+")
        cmd.add_argument("--source", type=Path, help="pinned upstream checkout (UV-21 reference only)")
        cmd.add_argument("--theme")
        cmd.add_argument("--tx-profile")
        if verb == "build":
            cmd.add_argument("--sotto", action="store_true", help="include upstream UV-21 digital voice receiver")
            cmd.add_argument("--output", type=Path)
            cmd.add_argument("--iq", action=argparse.BooleanOptionalAction, default=None)
    emu = sub.add_parser("emulate", help="start the pinned upstream UV-21 simulator")
    emu.add_argument("--target", required=True, choices=[uv21.TARGET, uv21.PHYSICAL_TARGET])
    emu.add_argument("--source", required=True, type=Path)
    emu.add_argument("--sotto", action="store_true")
    emu.add_argument("--host", default="127.0.0.1")
    emu.add_argument("--port", type=int, default=5057)
    catalog = sub.add_parser("catalog", help="inspect or stage a target-specific unsigned module catalog")
    catalog.add_argument("--target", required=True,
                         choices=[uv21.PHYSICAL_TARGET, uv21.TARGET,
                                  *portable_modules.TARGETS])
    catalog.add_argument("--portable", action="store_true",
                         help="shared-source catalog; native unsigned builds for K6/UV-21")
    catalog.add_argument("action", choices=["list", "plan", "stage"])
    catalog.add_argument("--source", type=Path, help="pinned upstream checkout, required for stage")
    catalog.add_argument("--output", type=Path, help="empty directory for unsigned staged module code")
    catalog.add_argument("--module", action="append", default=[], help="stage selected module id (repeatable)")
    check = sub.add_parser("size-check", help="compare matched linked K6 size reports")
    check.add_argument("--target", required=True, choices=targets())
    check.add_argument("--baseline", required=True, type=Path)
    check.add_argument("--candidate", required=True, type=Path)
    check.add_argument("--flash-growth", type=int, default=0)
    check.add_argument("--ram-growth", type=int, default=0)
    check.add_argument("--min-free", type=int, default=512)
    args = p.parse_args(argv)
    try:
        if args.verb=="module-coverage":
            data=module_coverage.inventory()
            result=(json.dumps(data["summary"],indent=2,sort_keys=True)
                    if args.format=="summary" else
                    json.dumps(data,indent=2,sort_keys=True)
                    if args.format=="json" else module_coverage.markdown(data))
            print(result)
            return 0
        if args.verb in ("targets", "target"):
            registry = targets()
            value = list(registry.values()) if args.verb == "targets" else registry[args.target]
            print(json.dumps(value, indent=2))
            return 0
        if args.verb == "catalog":
            if args.portable:
                if args.target not in portable_modules.TARGETS:
                    raise ValueError("portable catalog requires a native K6 or UV-21 target")
                names = args.module or list(portable_modules.CATALOG)
                if len(names) != len(set(names)):
                    raise ValueError("duplicate portable module selection")
                if args.action == "list" or args.action == "plan":
                    if args.output or args.source:
                        raise ValueError("portable list/plan accepts no build output/source")
                    print(json.dumps({
                        "schema": 1, "kind": "flux-portable-source-catalog",
                        "target": args.target, "signed": False,
                        "installable": False,
                        "modules": [portable_modules.admission(n,args.target)
                                    for n in names]
                    },indent=2))
                    return 0
                if not args.output:
                    raise ValueError("portable catalog staging requires --output")
                print(json.dumps(portable_modules.stage(
                    names,args.target,args.output,args.source),indent=2))
                return 0
            if args.target not in (uv21.PHYSICAL_TARGET,uv21.TARGET):
                raise ValueError("native U2M catalog cannot stage a K6 target; use --portable")
            if args.action == "plan":
                raise ValueError("native U2M catalog has no plan; use --portable")
            if args.action == "list":
                if args.output or args.module or args.source:
                    raise ValueError("catalog list does not accept --output, --module or --source")
                print(json.dumps({"target":args.target, "abi":"U2M","modules":uv21_catalog.entries(args.target)}, indent=2))
                return 0
            if not args.source or not args.output:
                raise ValueError("catalog stage requires --source and --output")
            print(json.dumps(uv21_catalog.stage(args.source,args.output,args.target,args.module), indent=2))
            return 0
        if args.verb == "emulate":
            return uv21.emulate(args.source, args.host, args.port, args.sotto)
        if args.target == "k6-fd6818":
            if args.verb == "size-check":
                raise ValueError("use linked-size checks on original-chip build receipts")
            if args.source is not None or (args.verb=="build" and (args.sotto or args.iq is not None or args.output is not None)):
                raise ValueError("original-chip OTA/voice/IQ output options require hardware validation")
            if args.packs == ["rx-only"]:
                if args.theme is not None or args.tx_profile is not None:
                    raise ValueError("RX-only research image has no theme or TX profile")
                if args.verb == "plan":
                    print(json.dumps({**targets()[args.target],"selected_profile":"rx-only"},indent=2))
                    return 0
                print(json.dumps(k6_original.build(),indent=2))
                return 0
            plan=describe_k6_packs(args.target,args.packs,theme=args.theme or "flux",tx_profile=args.tx_profile or "ce",enforce=args.verb=="build")
            if args.verb == "plan":
                print(json.dumps(plan,indent=2))
                return 0
            print(json.dumps(k6_full.build(args.packs,theme=plan["theme"],tx_profile=plan["tx_profile"]),indent=2))
            return 0
        if args.target in (uv21.TARGET, uv21.PHYSICAL_TARGET):
            if args.verb == "size-check":
                raise ValueError("K6 size-check is not valid for UV-21 reference")
            if args.packs != ["base"] or args.theme is not None or args.tx_profile is not None or (
                args.verb == "build" and args.iq is not None):
                raise ValueError("UV-21 reference supports only the upstream base build; no K6 pack flags")
            if args.verb == "plan":
                print(json.dumps(targets()[args.target], indent=2))
                return 0
            if args.output is not None:
                report=uv21.bundle(args.source,args.output,args.sotto,args.target)
            else:
                report=uv21.build(args.source,args.sotto,
                                  **({"target":args.target} if args.target == uv21.PHYSICAL_TARGET else {}))
            print(json.dumps(report,indent=2))
            return 0
        if getattr(args, "source", None) is not None:
            raise ValueError("--source applies only to the UV-21 reference")
        if getattr(args, "sotto", False):
            raise ValueError("--sotto applies only to the UV-21 reference")
        target = build_target(args.target)
        if args.verb == "size-check":
            result = compare_sizes(target, args.baseline, args.candidate,
                                   flash_growth=args.flash_growth, ram_growth=args.ram_growth,
                                   min_free=args.min_free)
            print(json.dumps(result, indent=2))
            return 0 if result["pass"] else 1
        cmd = [sys.executable, str(ROOT / "tools/k6.py"), args.verb, *args.packs]
        if args.theme is not None:
            cmd += ["--theme", args.theme]
        if args.tx_profile is not None:
            cmd += ["--tx-profile", args.tx_profile]
        if args.verb == "build":
            if args.output is not None:
                cmd += ["--output", str(args.output.expanduser().resolve())]
            if args.iq is not None:
                cmd += ["--iq" if args.iq else "--no-iq"]
        return subprocess.call(cmd, cwd=ROOT)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
