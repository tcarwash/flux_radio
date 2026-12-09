"""Pinned upstream UV-21 build/emulation; no serial or flash operations."""
import hashlib
import json
import importlib.util
import os
import shutil
import tempfile
import struct
import subprocess
import sys
from pathlib import Path

TARGET = "uv21-at32f421-reference"
PHYSICAL_TARGET = "uv21"
REV = "e8de83fa0574040a6309ad1a6a295b3977690027"
SOTTO_REV = "e28cb94086b80bef05fa1ee3d411e2ac7bb8209b"
FLASH_LIMIT = 60 * 1024
RAM_LIMIT = 16 * 1024


def _git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args],
                                   text=True).strip()


def validate_source(source, require_sotto=True):
    if source is None:
        raise ValueError("UV-21 reference requires --source pointing to a pinned upstream checkout")
    source = Path(source).expanduser().resolve()
    if _git(source, "rev-parse", "HEAD") != REV:
        raise ValueError("UV-21 upstream checkout is not at the pinned revision")
    if require_sotto and _git(source / "sotto", "rev-parse", "HEAD") != SOTTO_REV:
        raise ValueError("UV-21 Sotto checkout is not at the pinned revision")
    for p in ((source, source / "sotto") if require_sotto else (source,)):
        if _git(p, "status", "--porcelain", "--ignore-submodules=none"):
            raise ValueError(f"UV-21 reference must be clean: {p}")
    return source


def inspect_image(image, report, target=TARGET):
    if target not in (TARGET, PHYSICAL_TARGET):
        raise ValueError("unknown UV-21 target")
    sections = {}
    for line in report.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[0].startswith("."):
            name = fields[0]
            if name in sections:
                raise ValueError("duplicate ELF section")
            sections[name] = (int(fields[1]), int(fields[2]))
    if not {".text", ".data", ".bss"} <= sections.keys():
        raise ValueError("incomplete UV-21 ELF section report")
    if any(size < 0 for size, _ in sections.values()):
        raise ValueError("negative ELF section size")
    if not 8 <= len(image) <= FLASH_LIMIT:
        raise ValueError("UV-21 image outside application flash budget")
    sp, pc = struct.unpack_from("<II", image)
    if sp != 0x20004000 or not pc & 1 or not 0x08001000 <= (pc & ~1) < 0x08001000 + len(image):
        raise ValueError("UV-21 invalid application vector table")
    text, data, bss = (sections[k] for k in (".text", ".data", ".bss"))
    if text[1] != 0x08001000 or text[0] + data[0] != len(image):
        raise ValueError("UV-21 ELF and binary size mismatch")
    if data[1] != 0x20000000 or bss[1] < data[1] + data[0]:
        raise ValueError("UV-21 invalid RAM layout")
    used = bss[1] + bss[0] - 0x20000000
    if not 0 <= used < RAM_LIMIT:
        raise ValueError("UV-21 static RAM leaves no stack room")
    return {"target": target, "upstream": REV, "sotto": SOTTO_REV,
            "flash_bytes": len(image), "flash_free_bytes": FLASH_LIMIT - len(image),
            "static_ram_bytes": used, "ram_remaining_bytes": RAM_LIMIT - used,
            "sha256": hashlib.sha256(image).hexdigest(), "flash_allowed": False}


def lean_build_id():
    """Content fingerprint of the Flux-specific overlay, not just upstream REV.

    Printed in the firmware boot banner and bundled receipt, so a post-flash
    UART banner distinguishes two builds based on the same pinned upstream.
    """
    repo = Path(__file__).resolve().parents[1]
    names = (
        "radios/uv21-reference/lean-overlay.py",
        "radios/uv21-reference/uv21_horizontal.inc",
        "radios/uv21-reference/flux_panel.c",
        "radios/uv21-reference/flux_panel.h",
        "radios/uv21-reference/flux_theme_uart.h",
        "radios/uv21-reference/flux_rx_probe_uart.h",
        "c/common/flux_acquisition_evidence.h",
        "radios/uv21-reference/flux_module_ui2.h",
        "radios/uv21-reference/flux_module_ui2.c",
        "radios/uv21-reference/rf_rx.h",
        "c/common/flux_vfo.h",
        "c/common/flux_vfo.c",
        "c/common/flux_rx_health.h",
        "c/common/flux_rx_squelch.h",
        "c/common/flux_rx_squelch.c",
        "c/common/flux_display.h",
        "c/common/flux_display.c",
        "c/common/flux_widgets.h",
        "c/common/flux_widgets.c",
        "c/common/flux_theme.h",
        "c/common/flux_theme.c",
        "c/common/flux_rf.h",
        "c/common/flux_scan.h",
        "c/common/flux_surf_lens.h",
        "c/common/flux_surf_peaks.h",
        "c/common/flux_surf_sampling.h",
        "c/common/flux_input.h",
    )
    digest = hashlib.sha256(REV.encode("ascii"))
    for name in names:
        digest.update(name.encode("ascii") + b"\0")
        digest.update((repo / name).read_bytes())
    return "flux-" + digest.hexdigest()[:8]


def lean_build(source):
    """Copy only the required pinned source files; never edit the reference checkout."""
    overlay = Path(__file__).resolve().parents[1] / "radios/uv21-reference/lean-overlay.py"
    spec = importlib.util.spec_from_file_location("uv21_lean_overlay", overlay)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    output = source / "radios/uv21/build/flux-lean"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="flux-uv21-lean-") as tmp:
        root = Path(tmp)
        archive = subprocess.check_output(["git", "-C", str(source), "archive", REV,
            "radios/uv21", "c/common", "c/k6/k6_mem.c", "c/k6/k6_uldiv.c",
            "c/k6/k6_mod.h", "c/k6/k6_lib.h"])
        subprocess.run(["tar", "-xf", "-", "-C", str(root)], input=archive, check=True)
        mod.apply(root)
        # Copy only Flux-owned interfaces and adapter into the temporary tree.
        repo = Path(__file__).resolve().parents[1]
        for name in ("flux_acquisition_evidence.h", "flux_display.h", "flux_display.c", "flux_rf.h", "flux_scan.h", "flux_surf_lens.h", "flux_surf_peaks.h", "flux_surf_sampling.h", "flux_input.h", "flux_widgets.h", "flux_widgets.c", "flux_theme.h", "flux_theme.c", "flux_vfo.h", "flux_vfo.c", "flux_rx_health.h", "flux_rx_squelch.h", "flux_rx_squelch.c"):
            shutil.copyfile(repo / "c/common" / name, root / "c/common" / name)
        for name in ("rf_rx.h", "flux_panel.h", "flux_panel.c"):
            shutil.copyfile(repo / "radios/uv21-reference" / name, root / "radios/uv21/base" / name)
        subprocess.run(["make", "-C", str(root / "radios/uv21"), "base",
                        "BUILD_ID=" + lean_build_id()], check=True)
        built = root / "radios/uv21/build"
        for name in ("base.bin", "base.elf"):
            dest = output / name
            temp = output / (name + "." + str(os.getpid()))
            shutil.copyfile(built / name, temp)
            os.replace(temp, dest)
    return output


def build(source, sotto=False, target=TARGET):
    source = validate_source(source, require_sotto=sotto)
    if sotto:
        subprocess.run(["make", "-B", "-C", str(source / "radios/uv21"), "base"], check=True)
        directory = source / "radios/uv21/build"
    else:
        directory = lean_build(source)
    image = (directory / "base.bin").read_bytes()
    report = subprocess.check_output(["llvm-size", "-A", str(directory / "base.elf")], text=True)
    result = inspect_image(image, report, target=target)
    result["sotto_enabled"] = sotto
    if not sotto:
        result["build_id"] = lean_build_id()
    result["image"] = str(directory / "base.bin")
    return result


def bundle(source, output, sotto=False, target=PHYSICAL_TARGET):
    """Create a portable image/ELF/receipt bundle, never write a radio."""
    if target not in (TARGET, PHYSICAL_TARGET):
        raise ValueError("invalid UV-21 output target")
    output = Path(output).expanduser().resolve()
    if output.exists():
        raise ValueError("bundle destination already exists: " + str(output))
    result = build(source, sotto, target)
    source_bin = Path(result["image"])
    source_elf = source_bin.with_suffix(".elf")
    if not source_elf.is_file():
        raise ValueError("matched UV-21 ELF is missing")
    # Check the linked size again rather than trusting file names.
    if hashlib.sha256(source_bin.read_bytes()).hexdigest() != result["sha256"]:
        raise ValueError("UV-21 binary changed after build")
    output.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(source_bin,output/"firmware.bin")
    shutil.copyfile(source_elf,output/"firmware.elf")
    receipt = {**result,"image":"firmware.bin","elf":"firmware.elf",
               "schema":1,"bundle_version":1,
               "abi":"U2M","abi_version":2,"module_key_applied":False,
               "stock_restore_verified":False,
               "radio_writes":False,
               "warning":"This bundle is NOT an approved live flash command; "
                         "the factory startup page is not reconstructed. "
                         "No real module signing key has been embedded."}
    (output/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    return {**receipt,"bundle":str(output)}



def emulate(source, host, port, sotto=False):
    source = validate_source(source, require_sotto=sotto)
    if sotto:
        return subprocess.call([sys.executable, "-m", "sim.uv21",
                                "--host", host, "--port", str(port)], cwd=source)
    result = build(source)
    image = Path(result["image"])
    # A separate, pinned-source process owns the upstream board import, the
    # actual linked ELF symbols, and a target-scoped U2M emulator catalog.
    worker = Path(__file__).resolve().parent / "flux_uv21_emulator.py"
    return subprocess.call([sys.executable, str(worker),
                            "--source", str(source), "--image", str(image),
                            "--host", host, "--port", str(port)], cwd=source)
