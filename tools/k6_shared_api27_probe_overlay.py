#!/usr/bin/env python3
"""Opt-in API26/27 overlays for a separate copied C-resident Aura host.

Refuses the normal generated firmware directory. Offline/no radio access.
"""
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = 'Path(__file__).resolve().parent / "build/aura-fd6818b-port/src/app/pager.rs"'
OVERLAYS = ("apply-mode-registry.py", "apply-packet-mailbox.py",
            "apply-packet-dispatch.py")


def apply(work: Path) -> None:
    work = work.resolve()
    if not work.name.startswith("aura-shared-api27-copy"):
        raise ValueError("refusing to patch anything but an isolated API27 copy")
    pager = work / "src/app/pager.rs"
    main = work / "src/main.rs"
    if not pager.is_file() or not main.is_file():
        raise ValueError("missing copied Aura generated host")
    if "k6_shared_probe_init" not in main.read_text():
        raise ValueError("C resident initializer must be installed first")
    if not (work / "lib/libsotto_k6.a").is_file():
        raise ValueError("resident C archive missing")
    current = pager.read_text()
    signatures = ('#[link_name = "K6_SHARED_RESIDENT"]',
                  'unsafe extern "C" fn mod_mb_stage_packet(',
                  'mb_dispatch_loopback_provider')
    present = tuple(marker in current for marker in signatures)
    if all(present):
        # Re-running API26 then API27 otherwise duplicates the level clause.
        if current.count("pub stage_packet: unsafe extern") != 1:
            raise ValueError("generated API27 overlay is inconsistent")
        return
    if any(present):
        raise ValueError("refusing to mutate partially applied API27 copy")
    for name in OVERLAYS:
        src = ROOT / "firmware/k6-aura" / name
        code = src.read_text()
        if code.count(ANCHOR) != 1:
            raise ValueError(f"{name}: unexpected generated-path anchor")
        code = code.replace(ANCHOR, "Path(" + repr(str(pager)) + ")")
        exec(compile(code, str(src), "exec"),
             {"__file__": str(src), "Path": Path})
    result = pager.read_text()
    for needle in ('#[link_name = "K6_SHARED_RESIDENT"]',
                   "mod_mb_stage_packet", "mb_dispatch_loopback_provider"):
        if needle not in result:
            raise ValueError(f"generated API27 integration missing {needle}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("copy", type=Path)
    apply(p.parse_args().copy)
