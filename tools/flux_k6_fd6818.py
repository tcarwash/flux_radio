#!/usr/bin/env python3
"""Build an isolated *RX-only* original-FD6818 K6 image from a pinned Aura revision.

Does not mutate or reuse the original K6 build or the UV-21 worktree.
Never flashes, formats NOR, or sends serial commands.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REF = Path("/storage5/dev/aura-k6-fd6818-reference-20261208")
PIN = "edf3b98c3528f909b0e0f4dda80142a70c194ff0"
OVL = ROOT / "radios/k6/fd6818/rx_only_main.rs"
OUT = ROOT / "radios/k6/fd6818/build"
APP = 0x08002000
LIMIT = 122880


def verify(source: Path):
    if not (source / "Cargo.toml").is_file():
        raise ValueError("missing pinned original-chip Aura source")
    sha = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if sha != PIN:
        raise ValueError(f"upstream source revision mismatch: {sha}")
    if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
        raise ValueError("upstream reference must be clean")


def build(source: Path = REF):
    verify(source)
    OUT.mkdir(parents=True, exist_ok=True)
    # Everything, including cross-compiled Cargo build products, stays
    # beneath this dedicated worktree's ignored build directory.
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", str(source), "archive", "--format=tar", PIN], check=True, stdout=archive)
        archive.seek(0)
        src = OUT / "source"
        if src.exists():
            shutil.rmtree(src)
        src.mkdir()
        with tarfile.open(fileobj=archive, mode="r:") as tar:
            members = tar.getmembers()
            if any(not m.name or m.name.startswith("/") or ".." in Path(m.name).parts or m.issym() or m.islnk() for m in members):
                raise ValueError("unsafe archive")
            tar.extractall(src, members=members, filter="data")
    shutil.copyfile(OVL, src / "src/main.rs")
    # Compile the shared Flux scan contract as native Thumb code and link
    # into Rust via a local static archive. No changes to the pinned source.
    obj = OUT / "flux-k6-rx-scan.o"
    lib = OUT / "libflux_k6_rx.a"
    subprocess.run(["clang", "--target=thumbv6m-none-eabi",
                    "-mcpu=cortex-m0", "-mthumb", "-Oz",
                    "-ffreestanding", "-fno-builtin", "-nostdlib",
                    "-Wall", "-Wextra", "-Werror", "-c",
                    str(ROOT / "radios/k6/fd6818/rx_scan.c"), "-o", str(obj)], check=True)
    subprocess.run(["llvm-ar", "crs", str(lib), str(obj)], check=True)
    br = src / "build.rs"
    original = br.read_text()
    if not original.endswith("}" + chr(10)):
        raise ValueError("unexpected pinned Aura build script")
    link_lines = [
        '    println!("cargo:rustc-link-search=native={}", std::env::var("FLUX_K6_RX_LIB_DIR").unwrap());',
        '    println!("cargo:rustc-link-lib=static=flux_k6_rx");',
    ]
    br.write_text(original[:-2] + chr(10).join(link_lines) + chr(10) + "}" + chr(10))
    env = __import__("os").environ.copy()
    env["FLUX_K6_RX_LIB_DIR"] = str(OUT.resolve())
    env["CARGO_TARGET_DIR"] = str(OUT / "target")
    subprocess.run(["cargo", "+stable", "build", "--release", "--target", "thumbv6m-none-eabi", "--offline"], cwd=src, env=env, check=True)
    elf = OUT / "target/thumbv6m-none-eabi/release/aura"
    blob = OUT / "flux-k6-fd6818-rx-only.bin"
    subprocess.run(["llvm-objcopy", "-O", "binary", str(elf), str(blob)], check=True)
    data = blob.read_bytes()
    sp, reset = struct.unpack_from("<II", data)
    if not (8 < len(data) <= LIMIT and 0x20001028 <= sp <= 0x20006000
            and reset & 1 and APP <= (reset & ~1) < APP + len(data)):
        raise ValueError("bad K6 app vectors or oversized image")
    report = {
        "target": "k6-fd6818",
        "source_commit": PIN,
        "kind": "RX-only LCD no-storage no-TX research",
        "image_bytes": len(data),
        "flash_headroom_bytes": LIMIT - len(data),
        "image_sha256": hashlib.sha256(data).hexdigest(),
        "flash_allowed": False,
        "msp": hex(sp),
        "reset": hex(reset),
    }
    (OUT / "build-receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=REF)
    args = ap.parse_args()
    print(json.dumps(build(args.source), indent=2))


if __name__ == "__main__":
    main()
