#!/usr/bin/env python3
"""Browse the Flux module catalog and load compatible bundles over the cable."""
from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import io
import zipfile
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = Path(__file__).with_name("k6_store_templates")
FLUX_ART_DIR = Path(os.environ.get("K6_FLUX_ART_DIR", ROOT / "flux-art-kit/flux-arrays"))
THEME_LOGOS = FLUX_ART_DIR / "logos.py"
THEME_BOOT_SPLASH = FLUX_ART_DIR / "splash.bin"
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(<?([^\s)>]+)>?(?:\s+[^)]*)?\)")
HTML_IMAGE_RE = re.compile(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"']", re.I)


def theme_splash_preview_logos() -> list[list[int]]:
    """Load the same artwork arrays used by the firmware splash build."""
    names = ("FACTORY_LOGO", "DIAMOND_LOGO", "ANTENNA_LOGO")
    values = {}
    for statement in ast.parse(THEME_LOGOS.read_text()).body:
        if not isinstance(statement, ast.Assign):
            continue
        for target in statement.targets:
            if isinstance(target, ast.Name) and target.id in names:
                values[target.id] = ast.literal_eval(statement.value)
    logos = [values.get(name) for name in names]
    if any(not isinstance(rows, list) or len(rows) != 16
           or any(type(value) is not int or not 0 <= value <= 0xFFFF for value in rows)
           for rows in logos):
        raise ValueError(f"invalid theme preview logo artwork in {THEME_LOGOS}")
    return logos


def theme_boot_splash_bytes() -> list[int]:
    """The page-major boot bitmap used by the radio's stored-logo renderer."""
    data = THEME_BOOT_SPLASH.read_bytes()
    if len(data) != 1024:
        raise ValueError(f"invalid 128 by 64 boot artwork in {THEME_BOOT_SPLASH}")
    return list(data)


def default_config() -> Path:
    override = os.environ.get("FLUX_STORE_CONFIG") or os.environ.get("BLOWFANG_STORE_CONFIG")
    if override:
        return Path(override).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    legacy = base / "blowfang" / "module-store.json"
    return legacy if legacy.exists() else base / "flux" / "module-store.json"


def default_cache() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    legacy = base / "blowfang" / "module-store" / "repos"
    return legacy if legacy.exists() else base / "flux" / "module-store" / "repos"


def slug_for(source: str) -> str:
    parsed = urlparse(source)
    raw = Path(parsed.path).name if parsed.scheme else Path(source).name
    raw = re.sub(r"\.git$", "", raw, flags=re.I)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw).strip("-_").lower() or "module"
    digest = hashlib.sha256(source.encode()).hexdigest()[:8]
    return f"{slug[:36]}-{digest}"


def repo_url(source: str, commit: str) -> str | None:
    if source.startswith(("https://", "http://")):
        base = source.rstrip("/")
        if base.endswith(".git"):
            base = base[:-4]
        return f"{base}/tree/{commit}"
    return None


def readme_path(path: Path) -> Path | None:
    for name in ("README.md", "Readme.md", "readme.md", "README.rst", "README.txt"):
        candidate = path / name
        if candidate.is_file():
            return candidate
    return None


def readme_info(path: Path) -> dict:
    file = readme_path(path)
    if not file:
        return {"title": path.name, "summary": "No README found.", "readme": "", "screenshots": []}
    text = file.read_text(errors="replace")
    title = next((m.group(1).strip() for line in text.splitlines()
                  if (m := re.match(r"^#\s+(.+?)\s*#*\s*$", line))), path.name)
    paragraphs = re.split(r"\n\s*\n", text)
    summary = ""
    for paragraph in paragraphs:
        candidate = paragraph.strip()
        if not candidate or candidate.startswith(("#", "![", "<", "[![", "```")):
            continue
        candidate = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", candidate)
        candidate = re.sub(r"[*_`>#]", "", candidate)
        candidate = " ".join(candidate.split())
        if candidate:
            summary = candidate[:340]
            break
    images = []
    for alt, src in IMAGE_RE.findall(text):
        images.append({"alt": alt or title, "src": src})
    for src in HTML_IMAGE_RE.findall(text):
        if not any(image["src"] == src for image in images):
            images.append({"alt": title, "src": src})
    return {"title": title, "summary": summary or "No short description in README.",
            "readme": text, "readme_file": file.name, "screenshots": images[:8]}


SIM_SHOTS = {
    # prefix: (image suffix, manifest file, manifest method, alt text)
    'sim-run': ('-run.png', 'run-manifest.json', 'simulated_module_run',
                'K6 emulator screenshot of the module running'),
    'sim-catalog': ('-sim.png', 'manifest.json', 'simulated_catalog_selection',
                    'simulated on-radio Catalog selection (not a running module)'),
}


def _verified_sim_shot(root: Path, bundle_path: Path | None, prefix: str) -> dict | None:
    """Find a byte-matched K6 emulator screenshot for a local bundle.

    The recorded module SHA-256 prevents stale previews if the module binary is
    rebuilt independently. Third-party repos cannot supply or impersonate these
    local previews.
    """
    suffix, manifest_name, method, alt = SIM_SHOTS[prefix]
    if (root.parent.resolve() != (ROOT / 'local-modules').resolve() or bundle_path is None
            or not re.fullmatch(r'[a-z0-9_-]+', root.name)):
        return None
    shots = TEMPLATES / 'static' / 'module-shots'
    path = shots / f'{root.name}{suffix}'
    if not path.is_file():
        return None
    try:
        evidence = json.loads((shots / manifest_name).read_text())
        if evidence.get('method') != method:
            return None
        record = next((r for r in evidence['modules'] if r.get('slug') == root.name), None)
        bundle = json.loads((bundle_path / 'manifest.json').read_text())
        if record is None or not record.get('source_sha') or not record.get('pixel_sha'):
            return None
        entries = [m for m in bundle.get('library', []) if m.get('kind') == 'module']
        if len(entries) != 1 or entries[0].get('id') != record.get('id'):
            return None
        blob = (bundle_path / entries[0]['file']).read_bytes()
        if hashlib.sha256(blob).hexdigest() != record['source_sha']:
            return None
        return {'alt': f"{record['title']} — {alt}", 'src': f"{prefix}:{root.name}"}
    except (OSError, KeyError, ValueError, TypeError):
        return None


def bundled_sim_screenshot(root: Path, bundle_path: Path | None) -> dict | None:
    """Simulated Catalog selection, not a running-module screenshot."""
    return _verified_sim_shot(root, bundle_path, 'sim-catalog')


def bundled_run_screenshot(root: Path, bundle_path: Path | None) -> dict | None:
    """Emulator screenshot taken while the module itself was running."""
    return _verified_sim_shot(root, bundle_path, 'sim-run')


def sim_shot_prefix(src: str) -> str | None:
    prefix = src.partition(':')[0]
    return prefix if prefix in SIM_SHOTS and src.startswith(prefix + ':') else None


def find_bundle(path: Path) -> Path | None:
    candidates = [path / "manifest.json", path / "dist" / "manifest.json"]
    candidates.extend(sorted(path.glob("*/manifest.json")))
    for manifest_path in candidates:
        try:
            manifest = json.loads(manifest_path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if (isinstance(manifest, dict) and manifest.get("format") == 1 and isinstance(manifest.get("build_id"), str)
                and isinstance(manifest.get("library"), list)
                and isinstance(manifest.get("sha256"), dict)):
            return manifest_path.parent
    return None


def bundle_info(path: Path | None) -> dict | None:
    if path is None:
        return None
    try:
        manifest = json.loads((path / "manifest.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None
    modules = []
    for item in manifest.get("library", []):
        file_name = item.get("file")
        size = None
        if isinstance(file_name, str) and Path(file_name).name == file_name:
            try:
                size = (path / file_name).stat().st_size
            except OSError:
                size = None
        modules.append({
            "name": item.get("name", file_name or "Module"),
            "slot": item.get("slot"),
            "kind": item.get("kind", "module"),
            "level": item.get("level"),
            "bytes": size,
        })
    max_bytes = max((m["bytes"] for m in modules if m["bytes"] is not None), default=0)
    requires_legacy = any(
        m["kind"] != "module" or (m["bytes"] is not None and m["bytes"] + 24 > 7168)
        for m in modules
    )
    build_id = manifest.get("build_id", "")
    return {"path": path, "build": manifest.get("build", ""),
            "build_id": build_id if build_id and set(build_id) != {"0"} else None,
            "modules": modules,
            "max_bytes": max_bytes,
            "requires_legacy": requires_legacy}


STATUS_LABELS = {"tested": "Hardware tested", "targeted": "Flux targeted", "experimental": "Experimental", "wip": "WIP / port required", "blocked": "Blocked", "unreviewed": "Unreviewed"}
PACK_CAPS = {"scan": "scanner", "data": "fsk_rx", "designer": "designer", "sotto": "sotto", "ota": "ota"}


def local_compatibility(info, bundle):
    """Curated local status is not a claim of hardware validation."""
    status = info.get("status", "unreviewed")
    reason = None
    if bundle and info.get("source_module"):
        try:
            manifest = json.loads((bundle["path"] / "manifest.json").read_text())
            entries = manifest["library"]
            if len(entries) != 1 or entries[0].get("kind", "module") != "module":
                raise ValueError("expected one native module")
            entry = entries[0]
            name = entry["file"]
            if Path(name).name != name:
                raise ValueError("unexpected module filename")
            binary = (bundle["path"] / name).read_bytes()
            digest = hashlib.sha256(binary).hexdigest()
            if manifest["sha256"].get(name) != digest:
                raise ValueError("bundle checksum mismatch")
            if len(binary) + 48 + 1040 > 11776:
                raise ValueError("module exceeds compact Flux arena budget")
            if entry.get("level") != info.get("expected_api"):
                raise ValueError("stale module API; rebuild the local bundle")
            if info.get("expected_sha256") and digest != info["expected_sha256"] and manifest.get("flux_source_module") != info["source_module"]:
                raise ValueError("legacy or unknown Groundwave build; rebuild the compact gw_flux bundle")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            status, reason = "blocked", str(exc)
    return {"status": status, "status_label": STATUS_LABELS.get(status, STATUS_LABELS["unreviewed"]),
            "audience": "bench" if info.get("audience") == "bench" else "general",
            "blocked_reason": reason, "install_blocked": status in ("wip", "blocked"),
            "native_flux": info.get("native_flux") is True,
            "required_packs": info.get("required_packs", []),
            "required_caps": (["module_loader"] if status in ("tested", "targeted", "experimental") else []) + [PACK_CAPS[p] for p in info.get("required_packs", []) if p in PACK_CAPS]}


def catalog_install_flags(repo, acknowledge=False):
    if repo.get("install_blocked"):
        raise ValueError(repo.get("blocked_reason") or "This module is WIP and not cleared for the compact FD6818B host.")
    if repo.get("status") == "experimental" and not acknowledge:
        raise ValueError("Experimental module: acknowledge the hardware limitations before installing.")
    return [flag for cap in repo.get("required_caps", []) for flag in ("--require-capability", cap)]


class ModuleStore:
    def __init__(self, config: Path | None = None, cache: Path | None = None):
        self.config = (config or default_config()).expanduser()
        self.cache = (cache or default_cache()).expanduser()

    def configured_sources(self) -> list[dict]:
        try:
            data = json.loads(self.config.read_text())
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read catalog {self.config}: {exc}") from exc
        entries = data.get("sources", [])
        if not isinstance(entries, list):
            raise ValueError(f"{self.config}: 'sources' must be a list")
        return entries

    def disabled_defaults(self) -> list[str]:
        try:
            data = json.loads(self.config.read_text())
        except FileNotFoundError:
            return []
        return data.get("disabled_defaults", [])

    def default_sources(self) -> list[dict]:
        path = ROOT / "config" / "flux-catalog.json"
        try:
            data = json.loads(path.read_text())
        except FileNotFoundError:
            return []
        if data.get("format") != 1 or not isinstance(data.get("sources"), list):
            raise ValueError(f"{path}: invalid default catalog format")
        entries = []
        for item in data["sources"]:
            source = item["source"]
            ref = item.get("ref", "")
            if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?", source):
                raise ValueError(f"{path}: expected a GitHub HTTPS repository URL")
            entry = {"id": slug_for(source + "#" + ref), "source": source}
            if ref:
                entry["ref"] = ref
            entries.append(entry)
        return entries

    def local_policy(self) -> dict:
        path = ROOT / "config" / "flux-catalog.json"
        try:
            return json.loads(path.read_text())
        except FileNotFoundError:
            return {}

    def sources(self) -> list[dict]:
        entries = self.configured_sources()
        seen = {(e["source"], e.get("ref", "")) for e in entries}
        disabled = set(self.disabled_defaults())
        for entry in self.default_sources():
            key = (entry["source"], entry.get("ref", ""))
            if key not in seen and entry["id"] not in disabled:
                entries.append(entry)
                seen.add(key)
        configured_paths = {str(Path(e['source']).expanduser().resolve())
                            for e in entries if Path(e.get('source', '')).expanduser().is_dir()}
        directory = ROOT / 'local-modules'
        if not directory.is_dir():
            return entries
        archived = set(self.local_policy().get('archived_local', []))
        for path in sorted(directory.iterdir()):
            if not path.is_dir() or path.name in archived:
                continue
            source = str(path.resolve())
            # Local module bundles are useful artifacts in their own right; they don't need
            # a synthetic .git directory just to appear in the catalog. Git repos continue
            # to work as before, provided they contain an installable bundle.
            if source in configured_paths or find_bundle(path) is None:
                continue
            entries.append({'id': slug_for(source + '#'), 'source': source})
            configured_paths.add(source)
        return entries

    def save(self, entries: list[dict], disabled: list[str] | None = None) -> None:
        self.config.parent.mkdir(parents=True, exist_ok=True)
        temp = self.config.with_suffix(self.config.suffix + ".tmp")
        temp.write_text(json.dumps({"format": 1, "sources": entries,
                                    "disabled_defaults": self.disabled_defaults() if disabled is None else disabled}, indent=2) + "\n")
        temp.replace(self.config)

    def add(self, source: str, ref: str | None = None) -> dict:
        source = source.strip()
        local = Path(source).expanduser()
        if local.exists():
            source = str(local.resolve())
            if not local.is_dir():
                raise ValueError("a local source must be a module package or Git repository directory")
            if find_bundle(local) is None:
                try:
                    subprocess.run(["git", "-C", source, "rev-parse", "--is-inside-work-tree"],
                                   check=True, capture_output=True, text=True, timeout=10)
                except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
                    raise ValueError("a local source must contain an installable module package or be a Git checkout") from exc
        elif not source.startswith(("https://", "ssh://", "git@")):
            raise ValueError("source must be an HTTPS/SSH Git URL or an existing directory")
        entries = self.configured_sources()
        if any(e.get("source") == source and e.get("ref", "") == (ref or "") for e in self.sources()):
            raise ValueError("that source and ref are already in the catalog")
        entry = {"id": slug_for(source + "#" + (ref or "")), "source": source}
        if ref:
            entry["ref"] = ref
        entries.append(entry)
        self.sync(entry, refresh=True)
        self.save(entries, [i for i in self.disabled_defaults() if i != entry["id"]])
        return entry

    def remove(self, repo_id: str) -> bool:
        entries = self.configured_sources()
        kept = [e for e in entries if e.get("id") != repo_id]
        defaults = {e["id"] for e in self.default_sources()}
        disabled = self.disabled_defaults()
        is_default = repo_id in defaults and repo_id not in disabled
        if len(kept) == len(entries) and not is_default:
            return False
        if is_default:
            disabled.append(repo_id)
        self.save(kept, disabled)
        return True

    def location(self, entry: dict) -> Path:
        local = Path(entry["source"]).expanduser()
        if local.is_dir():
            return local.resolve()
        return self.cache / entry["id"]

    def sync(self, entry: dict, refresh: bool = False) -> Path:
        local = Path(entry["source"]).expanduser()
        if local.is_dir():
            return local.resolve()
        target = self.cache / entry["id"]
        if target.is_dir() and not refresh:
            return target
        self.cache.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target)
        cmd = ["git", "clone", "--depth", "1"]
        if entry.get("ref"):
            cmd += ["--branch", entry["ref"]]
        cmd += [entry["source"], str(target)]
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "git clone failed")
        return target

    def repo(self, entry: dict, refresh: bool = False) -> dict:
        path = self.sync(entry, refresh=refresh)
        info = readme_info(path)
        if path.parent == (ROOT / "local-modules").resolve():
            info.update(self.local_policy().get("local_metadata", {}).get(path.name, {}))
        try:
            if not (path / ".git").exists():
                raise FileNotFoundError("standalone bundle")
            commit = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"],
                                             text=True, stderr=subprocess.DEVNULL).strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            commit = "local"
        bundle_path = find_bundle(path)
        bundle = bundle_info(bundle_path)
        shots = [shot for shot in (bundled_run_screenshot(path, bundle_path),
                                   bundled_sim_screenshot(path, bundle_path)) if shot]
        if shots:
            info['screenshots'] = [*shots, *info['screenshots'][:8 - len(shots)]]
        return {**entry, **info, **local_compatibility(info, bundle), "path": path, "commit": commit,
                "source_link": repo_url(entry["source"], commit), "bundle": bundle}

    def catalog(self, available_caps: set[str] | None = None) -> list[dict]:
        repos = []
        for entry in self.sources():
            try:
                repos.append(self.repo(entry))
            except (OSError, RuntimeError, ValueError) as exc:
                repos.append({**entry, "title": entry.get("id", "Repository"),
                              "summary": f"Catalog refresh failed: {exc}",
                              "screenshots": [], "readme": "", "error": str(exc),
                              "bundle": None, "path": self.location(entry)})
        order = {"tested": 0, "targeted": 1, "experimental": 2, "unreviewed": 3, "wip": 4, "blocked": 5}
        items = sorted(repos, key=lambda repo: order.get(repo.get("status"), 2))
        if available_caps is None:
            return items
        from flux_catalog_filter import filter_local_metadata
        meta = self.local_policy().get("local_metadata", {})
        allowed = set(filter_local_metadata({"local_metadata": meta}, available_caps).keys())
        return [item for item in items if item.get("id") in allowed or item.get("name") in allowed]

    def by_id(self, repo_id: str, refresh: bool = False) -> dict:
        entry = next((e for e in self.sources() if e.get("id") == repo_id), None)
        if entry is None:
            raise KeyError(repo_id)
        return self.repo(entry, refresh=refresh)



LEGACY_SLOT_BYTES = 16384


def _slot_ranges(numbers):
    """Compact slot list, e.g. [1, 2, 3, 9] -> '01–03, 09'."""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(f"{a:02d}" if a == b else f"{a:02d}–{b:02d}" for a, b in runs)


def classify_inventory(slots):
    """Name non-module rows plainly and fold full-slot leftovers into one summary.

    A KUL2 library migrated with preserve_opaque keeps every non-erased legacy slot it
    could not type as an exact 16 KiB object. Those are pre-Flux data (on the bench radio,
    stock voice-prompt ADPCM), not modules, so listing each as "Unrecognized object"
    reads like a stuck module. Smaller unknown objects stay listed individually.
    """
    kept, leftover = [], []
    for slot in slots:
        if slot["kind"] == "unknown" and slot["size"] == LEGACY_SLOT_BYTES:
            leftover.append(slot["slot"])
            continue
        if slot["kind"] == "protected" and slot["slot"] >= 32:
            slot.update(kind="system", name="System record")
        kept.append(slot)
    summary = None
    if leftover:
        summary = {"slots": leftover, "ranges": _slot_ranges(leftover),
                   "count": len(leftover), "size": len(leftover) * LEGACY_SLOT_BYTES}
    return kept, summary


def create_app(store: ModuleStore | None = None):
    try:
        from flask import Flask, abort, flash, redirect, render_template, request, send_file, send_from_directory, session, url_for, jsonify
    except ImportError as exc:
        raise RuntimeError("Flask is required for the web UI; install tools/k6_store_requirements.txt") from exc

    app = Flask(__name__, template_folder=str(TEMPLATES), static_folder=str(TEMPLATES / "static"))
    app.secret_key = os.environ.get("FLUX_STORE_SECRET") or os.environ.get("BLOWFANG_STORE_SECRET") or secrets.token_bytes(32)
    catalog = store or ModuleStore()
    from k6_build_jobs import BuildJobs
    from k6_theme_library import ThemeLibrary
    build_jobs = BuildJobs()
    theme_library = ThemeLibrary()
    app.config["build_jobs"] = build_jobs
    app.config["module_store"] = catalog
    app.config["theme_library"] = theme_library
    from k6_catalog_coop import CoopJobs
    app.config["cooperative_jobs"] = CoopJobs()
    from k6_radio_control import ManagedRigctld
    app.config["rigctld_manager"] = ManagedRigctld()
    from k6_iq_jobs import IQCaptureJobs
    app.config["iq_capture_jobs"] = IQCaptureJobs()

    # Persist only the last port on the local server, not the signing key.
    # Restored preferences are a suggestion until explicitly confirmed.
    app.config["device_settings_path"] = Path(getattr(catalog, "config", default_config())).with_name("device-settings.json")
    # Independent SDR preferences: changing or forgetting the serial port
    # never overwrites the optional SDR receiver selection.
    app.config["sdr_settings_path"] = Path(getattr(catalog, "config", default_config())).with_name("rtl-sdr-settings.json")

    def saved_port():
        from k6_radio_discovery import load_device_prefs
        return load_device_prefs(app.config["device_settings_path"]).get("port", "")

    def radio_settings() -> dict:
        from k6_radio_discovery import load_device_prefs, stable_port_id
        prefs = load_device_prefs(app.config["device_settings_path"])
        port = session.get("radio_port", "")
        rid = session.get("radio_id", "") or (stable_port_id(port) if port else "")
        names = prefs.get("names", {})
        families = prefs.get("families", {})
        family = session.get("radio_family", "") or families.get(rid, "k6")
        name = names.get(rid, "") if rid else ""
        return {"port": port,
                "saved_port": prefs.get("port", ""),
                "key_file": session.get("radio_key_file", ""),
                "radio_id": rid,
                "radio_name": name,
                "radio_family": family}

    def sdr_settings():
        saved = {}
        try:
            source = json.loads(app.config["sdr_settings_path"].read_text())
            if (source.get("format") == 1 and type(source.get("index")) is int
                    and 0 <= source["index"] <= 15 and type(source.get("enabled")) is bool):
                saved = {"index": source["index"], "enabled": source["enabled"]}
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            pass
        active = session.get("sdr_selected", {})
        if not isinstance(active,dict) or type(active.get("index")) is not int or type(active.get("enabled")) is not bool:
            active = {"index": saved.get("index",0),"enabled":False}
        return {"index":active["index"], "enabled":active["enabled"],
                "saved":bool(saved), "saved_index":saved.get("index")}

    def serial_devices():
        try:
            from serial.tools import list_ports
            return sorted(({"device": p.device, "description": p.description}
                           for p in list_ports.comports()), key=lambda p: p["device"])
        except (ImportError, OSError):
            return []


    def cable_command(*args: str) -> list[str]:
        settings = radio_settings()
        if not settings["port"]:
            raise ValueError("Set the USB serial port in Device settings first.")
        command = [sys.executable, str(ROOT / "tools" / "k6_install.py"), "--port", settings["port"]]
        if settings["key_file"]:
            command += ["--key-file", settings["key_file"]]
        return command + list(args)

    def coop_allowed():
        # Local native execution is available by default, but never automatic.
        # Remote deployments still require explicit opt-in and access control.
        local_peer = request.remote_addr in ("127.0.0.1", "::1")
        # Also refuse a forwarded public Host header by default: a local
        # reverse proxy may appear as 127.0.0.1 to Flask.
        local_host = request.host.rsplit(":", 1)[0].strip("[]").lower() in (
            "localhost", "127.0.0.1", "::1")
        return (os.environ.get("FLUX_CATALOG_COOP_ENABLED", "1") == "1"
                and ((local_peer and local_host)
                     or os.environ.get("FLUX_CATALOG_COOP_REMOTE") == "1"))

    def radio_capabilities() -> dict:
        settings = radio_settings()
        if settings.get("radio_family") == "uv21":
            return {
                "family": "uv21",
                "label": "UV-21",
                "lcd_w": 128,
                "lcd_h": 160,
                "lcd_label": "128 × 160 RGB565",
                "color": True,
                "has_vfo_cat": False,
                "has_rigctld": False,
                "has_side_keys": False,
                "has_chirp_memories": False,
                "storage_label": "NOR user store",
            }
        return {
            "family": "k6",
            "label": "UV-K6",
            "lcd_w": 128,
            "lcd_h": 64,
            "lcd_label": "128 × 64 LCD",
            "color": False,
            "has_vfo_cat": True,
            "has_rigctld": True,
            "has_side_keys": True,
            "has_chirp_memories": True,
            "storage_label": "SPI library",
        }

    @app.context_processor
    def inject_radio_settings():
        return {"radio_settings": radio_settings(),
                "radio_caps": radio_capabilities(),
                "live_radio_token": session.setdefault("live_radio_token", secrets.token_urlsafe(32)),
                "live_coop_allowed": coop_allowed()}

    @app.get("/memories")
    def memories_page():
        from k6_memories import builtins
        return render_template("memories.html", packs=builtins(), memory_token=session.setdefault("memory_token",secrets.token_urlsafe(32)))

    @app.post("/memories/radio")
    def memories_radio():
        from k6_memory_radio import operate
        from k6_install import InstallError
        data=request.get_json(silent=True)
        if not isinstance(data,dict):return jsonify(error="Invalid request"),400
        token=session.get("memory_token","")
        if not token or not secrets.compare_digest(token,str(data.get("token",""))):abort(403)
        action=data.get("action")
        if action not in ("read","merge","replace","recover"):return jsonify(error="Unknown action"),400
        if action!="read" and data.get("confirm")!=action: return jsonify(error="Confirm radio write first"),400
        settings=radio_settings()
        if not settings["port"]:return jsonify(error="Select serial port in Device settings first"),400
        try:return jsonify(operate(settings["port"],settings["key_file"],action,data.get("channels")))
        except (ValueError,OSError,InstallError) as e:return jsonify(error=str(e)),400

    @app.post("/memories/radio/<what>")
    def memories_read_radio(what):
        from k6_radio_memories import read_radio
        from k6_install import InstallError
        if what not in ("location", "channels"):
            return jsonify(error="Unknown radio read"), 404
        port = radio_settings()["port"]
        if not port:
            return jsonify(error="Set the USB serial port in Device settings first."), 400
        data = request.get_json(silent=True)
        token = session.get("memory_token", "")
        if not isinstance(data, dict) or not token or not secrets.compare_digest(token, str(data.get("token", ""))):
            abort(403)
        try:
            return jsonify(read_radio(port, what, legacy=True) if request.args.get("legacy") == "1" else read_radio(port, what))
        except (InstallError, OSError, ValueError) as exc:
            return jsonify(error=str(exc)), 502

    @app.post("/memories/radio/live-bank")
    def memories_live_bank():
        from k6_memory_radio import operate_live_read
        from k6_install import InstallError
        data=request.get_json(silent=True)
        token=session.get("memory_token","")
        if not isinstance(data,dict) or not token or not secrets.compare_digest(token,str(data.get("token",""))):abort(403)
        port=radio_settings()["port"]
        if not port:return jsonify(error="Select serial port in Device settings first"),400
        try:return jsonify(operate_live_read(port))
        except (ValueError,OSError,InstallError) as exc:return jsonify(error=str(exc)),502

    @app.post("/radio/live/<action>")
    def radio_live(action):
        from types import SimpleNamespace
        from k6_live import LiveLink
        from k6_install import InstallError, open_port
        from k6_port_lock import serial_lock
        if action not in ("status", "tune"):
            return jsonify(error="Unsupported live radio action"), 404
        port = radio_settings()["port"]
        if not port:
            return jsonify(error="Set the USB serial port in Device settings first."), 400
        payload = request.get_json(silent=True)
        token=session.get("live_radio_token","")
        if not isinstance(payload,dict) or not token or not secrets.compare_digest(token,str(payload.get("token",""))):
            abort(403)
        hz = payload.get("hz") if isinstance(payload, dict) else None
        if action == "tune" and (type(hz) is not int or not
                (136_000_000 <= hz <= 174_000_000 or 400_000_000 <= hz <= 480_000_000) or hz % 10):
            return jsonify(error="Enter a VHF/UHF frequency in Hz (10 Hz resolution)."), 400
        try:
            manager = app.config["rigctld_manager"]
            if manager.status()["state"] == "running":
                return jsonify(manager.with_link(port, lambda link: link.status() if action == "status" else link.tune(hz)))
            with serial_lock(port), open_port(SimpleNamespace(port=port)) as serial:
                link = LiveLink(serial)
                return jsonify(link.status() if action == "status" else link.tune(hz))
        except (InstallError, OSError, ValueError) as exc:
            return jsonify(error=str(exc)), 502

    @app.post("/radio/coop/<action>")
    def radio_cooperative(action):
        # No browser request talks directly to UART during a native run.
        # The private server worker retains the exclusive process port lock.
        from k6_catalog_coop import CoopJobs
        from k6_install import InstallError
        if not coop_allowed():
            return jsonify(error="Native module controls are disabled or require local access."), 403
        if action not in ("current", "start", "status", "cancel", "recover"):
            return jsonify(error="Unsupported cooperative action"), 404
        data = request.get_json(silent=True)
        owner = session.get("live_radio_token", "")
        if not isinstance(data, dict) or not owner or not secrets.compare_digest(
                owner, str(data.get("token", ""))):
            abort(403)
        jobs: CoopJobs = app.config["cooperative_jobs"]
        if action == "current":
            return jsonify(jobs.current(owner))
        if action == "start":
            # Higher API modules are unrestricted native code. Require an
            # explicit acknowledgment on every launch, never auto-launch.
            if data.get("confirm") != "run" or data.get("higher_api_ack") is not True:
                return jsonify(error="Confirm trusted native API-25 execution first."), 400
            port = radio_settings()["port"]
            if not port:
                return jsonify(error="Select a USB serial port first."), 400
            slot = data.get("slot")
            timeout = data.get("timeout", 30)
            try:
                return jsonify(jobs.start(owner=owner, port=port, slot=slot,
                                          key_file=radio_settings()["key_file"],
                                          timeout=timeout)), 202
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
            except RuntimeError as exc:
                return jsonify(error=str(exc)), 409
        if action == "recover":
            if data.get("confirm") != "recheck":
                return jsonify(error="Confirm a read-only radio recheck."), 400
            try:
                return jsonify(jobs.recheck_unknown(owner, radio_settings()["port"]))
            except RuntimeError as exc:
                return jsonify(error=str(exc)), 409
            except (ValueError, OSError, InstallError) as exc:
                return jsonify(error=str(exc)), 502
        job_id = data.get("id")
        if not isinstance(job_id, str) or len(job_id) > 100:
            return jsonify(error="Invalid job ID."), 400
        try:
            return jsonify(jobs.cancel(owner, job_id) if action == "cancel"
                           else jobs.snapshot(owner, job_id))
        except KeyError:
            return jsonify(error="Unknown cooperative run."), 404

    @app.post("/memories/import")
    def memories_import():
        from k6_memories import read_csv, read_pack
        try:
            f = request.files["file"]
            data = f.read(2 * 1024 * 1024 + 1)
            if len(data) > 2 * 1024 * 1024:
                raise ValueError("Memory file exceeds 2 MB")
            return jsonify(channels=(read_csv if f.filename.lower().endswith(".csv") else read_pack)(data.decode("utf-8-sig")))
        except (ValueError, KeyError, UnicodeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.post("/memories/export")
    def memories_export():
        from flask import Response
        from k6_memories import pack, write_csv
        try:
            data = request.get_json()
            rows = data["channels"]
            if not isinstance(rows, list) or len(rows) > 10000 or not all(isinstance(r, dict) for r in rows):
                raise ValueError("Invalid channel list")
            csv_format = data.get("format") == "csv"
            body = write_csv(rows) if csv_format else json.dumps(pack(data.get("name", "My memories"), rows), indent=2)
            ext = "csv" if csv_format else "fluxmem"
            return Response(body, mimetype="text/csv" if csv_format else "application/json", headers={"Content-Disposition": f'attachment; filename="memories.{ext}"'})
        except (ValueError, KeyError, TypeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.get("/memories/repeaters")
    def memories_repeaters():
        from k6_memories import repeaters
        try:
            rows = repeaters(float(request.args["lat"]), float(request.args["lon"]), float(request.args["radius"]), request.args.get("band", "all"), request.args.get("open", "1") == "1")
            return jsonify(channels=rows)
        except (ValueError, KeyError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError:
            return jsonify(error="HearHam is temporarily unavailable"), 502

    def device_return_job(job_id):
        # Accept only an existing build ID, never an arbitrary redirect URL.
        if job_id:
            try:
                app.config['build_jobs'].get(job_id)
                return job_id
            except KeyError:
                pass
        return None

    @app.get("/settings")
    def settings_page():
        return render_template("settings.html", settings=radio_settings(), devices=serial_devices(),
                               sdr=sdr_settings(), return_job=device_return_job(request.args.get("build")))

    @app.post("/settings")
    def save_settings():
        return_job = device_return_job(request.form.get("build"))
        port = request.form.get("port", "").strip()
        key_file = request.form.get("key_file", "").strip()
        if not port:
            flash("Enter the serial device, such as /dev/ttyUSB0 or COM5.", "error")
            return render_template("settings.html", settings={"port": port, "key_file": key_file, "saved_port": saved_port()}, devices=serial_devices(), sdr=sdr_settings(), return_job=return_job), 400
        from k6_radio_discovery import load_device_prefs, save_device_prefs, stable_port_id, _probe_uv21
        rid = stable_port_id(port)
        prefs = load_device_prefs(app.config["device_settings_path"])
        saved_fam = prefs.get("families", {}).get(rid, "")
        if saved_fam.startswith("uv21") or _probe_uv21(port, timeout=0.4):
            family = "uv21"
        else:
            family = "k6"
        session["radio_port"] = port
        session["radio_id"] = rid
        session["radio_family"] = family
        session["radio_key_file"] = key_file
        if request.form.get("remember_port") == "yes":
            try:
                save_device_prefs(app.config["device_settings_path"], port=port, radio_id=rid, family=family)
            except OSError:
                flash("Port selected for this session, but could not save it for next time.", "error")
        elif request.form.get("remember_port") == "no":
            try:
                save_device_prefs(app.config["device_settings_path"], port="")
            except OSError:
                flash("Could not clear the remembered port.", "error")
        flash("Radio port selected. Confirm the cable is still connected before writing.", "success")
        return redirect(url_for("build_status", job_id=return_job)) if return_job else redirect(url_for("settings_page"))

    @app.get("/api/radios/discover")
    def api_radios_discover():
        if not coop_allowed():
            return jsonify(error="Radio discovery is restricted to local Catalog clients"), 403
        from k6_radio_discovery import discover_radios
        busy = {}
        manager = app.config.get("rigctld_manager")
        managed = manager.status() if manager is not None else {}
        if managed.get("state") in ("running", "starting", "stopping") and managed.get("port"):
            s = radio_settings()
            fam = s.get("radio_family", "k6")
            k6_t = active_k6_target()
            busy[managed["port"]] = {
                "family": fam,
                "family_label": "UV-21" if fam == "uv21" else "UV-K6",
                "target_id": "uv21-slim" if fam == "uv21" else "k6",
                "build_id": "",
                "protocol": 2 if k6_t == "k6-fd6818" else 5,
                "chip": "AT32F421" if fam == "uv21" else ("0x4819" if k6_t == "k6-fd6818" else "0x4829"),
            }
        radios = discover_radios(
            app.config["device_settings_path"],
            timeout=0.6,
            active_busy_radios=busy or None,
        )
        return jsonify(ok=True, radios=radios, active=radio_settings())

    @app.post("/api/radios/select")
    def api_radios_select():
        if not coop_allowed():
            return jsonify(error="Radio selection is restricted to local Catalog clients"), 403
        from k6_radio_discovery import detect_k6_chip_target, save_device_prefs, stable_port_id
        data = request.get_json(silent=True) or request.form
        port = str(data.get("port", "")).strip()
        family = str(data.get("family", "k6")).strip() or "k6"
        rid = str(data.get("id", "")).strip() or (stable_port_id(port) if port else "")
        chip_target = str(data.get("chip_target", "")).strip()
        if not port:
            return jsonify(error="Missing port"), 400
        if family == "k6" and not chip_target:
            chip_target = detect_k6_chip_target(port, info=data if "protocol" in data or "chip" in data else None)
        session["radio_port"] = port
        session["radio_family"] = family
        session["radio_id"] = rid
        if chip_target:
            session["k6_chip_target"] = chip_target
        save_device_prefs(app.config["device_settings_path"], port=port, radio_id=rid,
                          family=(chip_target if family == "k6" and chip_target else family))
        return jsonify(ok=True, active=radio_settings(), k6_target=active_k6_target())

    @app.post("/api/radios/rename")
    def api_radios_rename():
        if not coop_allowed():
            return jsonify(error="Radio naming is restricted to local Catalog clients"), 403
        from k6_radio_discovery import save_device_prefs
        data = request.get_json(silent=True) or request.form
        rid = str(data.get("id", "")).strip()
        name = str(data.get("name", "")).strip()
        port = str(data.get("port", "")).strip()
        family = str(data.get("family", "")).strip()
        if not rid:
            return jsonify(error="Missing radio id"), 400
        prefs = save_device_prefs(app.config["device_settings_path"], radio_id=rid, name=name)
        synced = False
        if name and family != "uv21" and not rid.startswith("uv21"):
            if not port:
                s = radio_settings()
                if s.get("radio_id") == rid and s.get("port"):
                    port = s["port"]
            if port:
                try:
                    from k6_install import open_port
                    from k6_live import LiveLink
                    from types import SimpleNamespace
                    conn = open_port(SimpleNamespace(port=port))
                    try:
                        synced = LiveLink(conn, timeout=0.6).set_device_name(name)
                    finally:
                        conn.close()
                except Exception:
                    synced = False
        return jsonify(ok=True, id=rid, name=prefs.get("names", {}).get(rid, ""), radio_name_synced=synced)

    @app.get("/uv21")
    def uv21_area():
        from k6_targets import load_targets
        from k6_feature_packs import TX_PROFILES, DEFAULT_TX_PROFILE
        all_targets = load_targets().get("targets", {})
        uv21_targets = {k: v for k, v in all_targets.items() if k.startswith("uv21")}
        u2m_dir = ROOT / "build" / "uv21" / "uv21-slim"
        built_modules = sorted(p.stem for p in u2m_dir.glob("*.u2m")) if u2m_dir.is_dir() else []
        return render_template("uv21.html", settings=radio_settings(), uv21_targets=uv21_targets,
                               tx_profiles=TX_PROFILES, selected_tx_profile=session.get("uv21_tx_profile", DEFAULT_TX_PROFILE),
                               built_modules=built_modules,
                               live_token=session.setdefault("live_radio_token", secrets.token_urlsafe(32)))

    @contextlib.contextmanager
    def _uv21_open_link(port: str):
        uv21_tools = Path("/home/tyler/dev/flux-uv21-consolidated-20261212/tools")
        if str(uv21_tools) not in sys.path:
            sys.path.insert(0, str(uv21_tools))
        import serial
        from flux_live_serial import UV21Link
        s = serial.Serial(port=None, baudrate=115200, timeout=0.1, exclusive=True)
        s.dtr = False; s.rts = False; s.port = port; s.open()
        try:
            time.sleep(0.15)
            s.reset_input_buffer()
            yield UV21Link(s, timeout=5.0)
        finally:
            s.close()

    def _uv21_post_guard():
        if not coop_allowed():
            return None, (jsonify(error="Restricted to local Catalog clients"), 403)
        data = request.get_json(silent=True) or {}
        tok = str(request.form.get("token", "") or data.get("token", ""))
        expected = session.get("live_radio_token", "")
        if not expected or not secrets.compare_digest(expected, tok):
            return None, (jsonify(error="Invalid CSRF token"), 403)
        port = str(data.get("port", "") or request.form.get("port", "") or radio_settings().get("port", "")).strip()
        if not port:
            return None, (jsonify(error="No UV-21 serial port selected"), 400)
        return (port, data), None

    @app.post("/uv21/build")
    def uv21_build_target():
        if not coop_allowed():
            return jsonify(error="Local builds are restricted to local Catalog clients"), 403
        from k6_feature_packs import validate_tx_profile, DEFAULT_TX_PROFILE
        dest = "profiles" if request.form.get("next") == "profiles" else "uv21_area"
        packs = set(request.form.getlist("pack"))
        target = request.form.get("target", "").strip()
        if not target:
            target = "uv21-generic" if ("surf" in packs or "explore" in packs) else "uv21-slim"
        tx_profile = request.form.get("tx_profile", DEFAULT_TX_PROFILE).strip()
        try:
            tx_profile = validate_tx_profile(tx_profile)
        except ValueError:
            flash("Unsupported transmit band profile.", "error")
            return redirect(url_for(dest))
        session["uv21_tx_profile"] = tx_profile
        if target not in ("uv21-slim", "uv21-generic"):
            flash("Unsupported UV-21 build target.", "error")
            return redirect(url_for(dest))
        env = dict(os.environ, K6_TX_PROFILE=tx_profile)
        proc = subprocess.run(
            ["sh", str(ROOT / "firmware" / "k6-aura" / "build-target.sh"), "--target", target],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
        )
        if proc.returncode == 0:
            flash(f"Built {target}: " + (proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "ok"), "success")
        else:
            flash(f"Build {target} failed: " + (proc.stderr or proc.stdout)[-300:], "error")
        return redirect(url_for(dest))

    @app.get("/uv21/screenshot")
    def uv21_screenshot():
        if not coop_allowed():
            return jsonify(error="Restricted to local Catalog clients"), 403
        port = request.args.get("port", "").strip() or radio_settings().get("port", "")
        if not port:
            return jsonify(error="No UV-21 serial port selected"), 400
        import io
        from PIL import Image
        with _uv21_open_link(port) as link:
            raw = link.screenshot()
        img = Image.new("RGB", (128, 160))
        px = img.load()
        for y in range(160):
            for x in range(128):
                i = (y * 128 + x) * 2
                v = (raw[i] << 8) | raw[i + 1]
                px[x, y] = (((v >> 11) & 0x1F) * 255 // 31, ((v >> 5) & 0x3F) * 255 // 63, (v & 0x1F) * 255 // 31)
        buf = io.BytesIO()
        img.resize((256, 320), Image.NEAREST).save(buf, format="PNG")
        from flask import Response
        return Response(buf.getvalue(), mimetype="image/png")

    @app.post("/api/uv21/key")
    def uv21_key():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        key = str(data.get("key", "")).strip().upper()
        is_long = bool(data.get("long", False))
        with _uv21_open_link(port) as link:
            return jsonify(link.virtual_key(key, long=is_long))

    @app.get("/api/uv21/status")
    def uv21_status():
        if not coop_allowed():
            return jsonify(error="Restricted to local Catalog clients"), 403
        port = request.args.get("port", "").strip() or radio_settings().get("port", "")
        if not port:
            return jsonify(error="No UV-21 serial port selected"), 400
        with _uv21_open_link(port) as link:
            return jsonify(link.status())

    def _pack_fpa1_colors(colors: list[str]) -> tuple[bytes, bytes]:
        if not isinstance(colors, list) or len(colors) != 7:
            raise ValueError("Expected 7 RGB hex colors")
        raw14 = bytearray()
        for c in colors:
            s = str(c).strip().lstrip("#")
            if len(s) != 6:
                raise ValueError(f"Invalid hex color: {c}")
            r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
            rgb565 = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
            raw14.extend(rgb565.to_bytes(2, "big"))
        crc = 0
        for byte in raw14:
            crc ^= byte << 8
            for _ in range(8):
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
        return bytes(raw14), b"FPA1" + bytes(raw14) + crc.to_bytes(2, "big")

    @app.post("/api/uv21/theme/preview")
    def uv21_theme_preview():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        try:
            raw14, fpa1 = _pack_fpa1_colors(data.get("colors"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        crc = int.from_bytes(fpa1[-2:], "big")
        with _uv21_open_link(port) as link:
            r = link.exchange(f"th set {raw14.hex()} {crc:04x}", r"th ok set|th bad .*", "th").group(0)
        return jsonify(ok=r.startswith("th ok"), reply=r)

    @app.post("/api/uv21/theme/reset")
    def uv21_theme_reset():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, _ = ctx
        with _uv21_open_link(port) as link:
            r = link.exchange("th reset", r"th ok reset|th bad .*", "th").group(0)
        return jsonify(ok=r.startswith("th ok"), reply=r)

    @app.post("/api/uv21/theme/install")
    def uv21_theme_install():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        slot_id = int(data.get("id", 16))
        if not 10 <= slot_id < 240:
            return jsonify(error="Theme slot id must be 10..239"), 400
        try:
            _, fpa1 = _pack_fpa1_colors(data.get("colors"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        import zlib
        crc32 = zlib.crc32(fpa1) & 0xFFFFFFFF
        def crc16_xmodem(buf):
            c = 0
            for b in buf:
                c ^= b << 8
                for _ in range(8):
                    c = ((c << 1) ^ 0x1021) & 0xFFFF if (c & 0x8000) else (c << 1) & 0xFFFF
            return c
        with _uv21_open_link(port) as link:
            link.exchange(f"um b {len(fpa1):04x}", r"um ok b", "um")
            link.exchange(f"um w 0000 {fpa1.hex()} {crc16_xmodem(fpa1):04x}", r"um ok 0000", "um")
            r = link.exchange(f"fs put {slot_id:02x} {crc32:08x}", r"fs ok put .*|fs bad .*", "fs").group(0)
        return jsonify(ok=r.startswith("fs ok"), id=slot_id, reply=r)

    @app.get("/api/uv21/modules")
    def uv21_modules():
        if not coop_allowed():
            return jsonify(error="Restricted to local Catalog clients"), 403
        port = request.args.get("port", "").strip() or radio_settings().get("port", "")
        if not port:
            return jsonify(error="No UV-21 serial port selected"), 400
        with _uv21_open_link(port) as link:
            st = link.status()
            link.send("fs list")
            items = []
            deadline = time.monotonic() + 3.0
            while True:
                ln = link.read_line(deadline)
                m = re.match(r"fs object id=([0-9a-f]{2}) len=(\d+) kind=(\S+)", ln)
                if m:
                    items.append({"id": int(m[1], 16), "len": int(m[2]), "kind": m[3]})
                if ln.startswith("fs list") or ln.startswith("fs bad"):
                    break
        return jsonify(status=st, modules=items)

    @app.post("/api/uv21/format")
    def uv21_format():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, _ = ctx
        with _uv21_open_link(port) as link:
            r = link.exchange("fs format", r"fs ok format|fs bad .*", "fs").group(0)
        return jsonify(ok=r.startswith("fs ok"), reply=r)

    @app.post("/api/uv21/modules/install")
    def uv21_module_install():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        name = str(data.get("name", "") or request.form.get("name", "")).strip().lower()
        slot_id = int(data.get("id", 0) or (1 if name == "explore" else 2 if name == "surf" else 3))
        if not re.fullmatch(r"[a-z0-9_-]+", name) or not 0 <= slot_id < 255:
            return jsonify(error="Invalid module name or id"), 400
        u2m_path = ROOT / "build" / "uv21" / "uv21-slim" / f"{name}.u2m"
        if not u2m_path.is_file():
            return jsonify(error=f"Built module {name}.u2m not found"), 404
        key_path = Path.home() / ".config" / "flux" / "k6-mod.key"
        if not key_path.is_file():
            return jsonify(error="Signing key ~/.config/flux/k6-mod.key missing"), 400
        uv21_root = Path("/home/tyler/dev/flux-uv21-consolidated-20261212")
        for p in (str(uv21_root), str(uv21_root / "tools")):
            if p not in sys.path: sys.path.insert(0, p)
        import struct, zlib, flux_uv21_library as lib
        from modem import k6mod
        raw = u2m_path.read_bytes()
        magic, _ver, clen, entry, mod_ser, level, _kind, _res, _oid = struct.unpack("<3sBHHIBBBB", raw[:16])
        if magic != b"U2M" or len(raw) != 16 + clen + 8:
            return jsonify(error="Invalid U2M envelope"), 400
        code = raw[16:16 + clen]
        label = name.upper()[:12]
        if not code.startswith(b"K6NM"):
            code, entry = lib.named_code(code, entry, label)
        signed = lib.envelope(code, entry, mod_ser, k6mod.read_key(str(key_path)), slot_id, level=level)
        crc = zlib.crc32(signed) & 0xFFFFFFFF
        def crc16_xmodem(buf):
            c = 0
            for b in buf:
                c ^= b << 8
                for _ in range(8):
                    c = ((c << 1) ^ 0x1021) & 0xFFFF if (c & 0x8000) else (c << 1) & 0xFFFF
            return c
        with _uv21_open_link(port) as link:
            link.exchange(f"um b {len(signed):04x}", r"um ok b", "um")
            for off in range(0, len(signed), 48):
                chunk = signed[off:off + 48]
                link.exchange(f"um w {off:04x} {chunk.hex()} {crc16_xmodem(chunk):04x}", rf"um ok {off:04x}", "um")
            reply = link.exchange(f"fs put {slot_id:02x} {crc:08x}", r"fs ok put .*|fs bad .*", "fs").group(0)
        return jsonify(ok=reply.startswith("fs ok"), id=slot_id, len=len(signed), reply=reply)

    @app.post("/api/uv21/modules/remove")
    def uv21_module_remove():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        slot_id = int(data.get("id", -1))
        if not 0 <= slot_id < 255:
            return jsonify(error="Invalid slot id"), 400
        with _uv21_open_link(port) as link:
            r = link.exchange(f"fs remove {slot_id:02x}", r"fs ok remove .*|fs bad .*", "fs").group(0)
        return jsonify(ok=r.startswith("fs ok"), reply=r)

    @app.post("/api/uv21/modules/run")
    def uv21_module_run():
        ctx, err = _uv21_post_guard()
        if err: return err
        port, data = ctx
        slot_id = int(data.get("id", -1))
        if not 0 <= slot_id < 255:
            return jsonify(error="Invalid slot id"), 400
        with _uv21_open_link(port) as link:
            r = link.exchange(f"fs run {slot_id:02x}", r"fs run .*|fs bad .*", "fs").group(0)
        return jsonify(ok=r.startswith("fs run"), reply=r)

    @app.post("/settings/sdr")
    def save_sdr_settings():
        # Explicit, CSRF-protected user opt-in. No tuner is opened and radio
        # serial settings are completely independent of this optional value.
        if not coop_allowed():
            return jsonify(error="RTL-SDR settings are restricted to local Catalog clients"), 403
        token = session.get("live_radio_token", "")
        if not token or not secrets.compare_digest(token,str(request.form.get("token",""))):
            abort(403)
        index = request.form.get("index", "0")
        mode = request.form.get("enabled", "no")
        remember = request.form.get("remember", "no")
        if (not isinstance(index,str) or not index.isascii() or not index.isdigit()
                or len(index)>2 or not 0 <= int(index) <= 15 or
                mode not in ("yes","no") or remember not in ("yes","no")):
            return jsonify(error="Select a valid RTL-SDR index (0–15) and option"), 400
        selected = {"index":int(index),"enabled":mode == "yes"}
        path = app.config["sdr_settings_path"]
        try:
            if remember == "yes":
                import tempfile
                path.parent.mkdir(parents=True,exist_ok=True)
                fd,temp = tempfile.mkstemp(prefix=".rtl-sdr-",dir=path.parent)
                try:
                    with os.fdopen(fd,"w") as file:
                        json.dump({"format":1,**selected},file)
                    os.chmod(temp,0o600)
                    os.replace(temp,path)
                finally:
                    Path(temp).unlink(missing_ok=True)
            else:
                path.unlink(missing_ok=True)
        except OSError as exc:
            return jsonify(error="Could not update optional SDR preferences: "+str(exc)), 500
        session["sdr_selected"] = selected
        # Bind a capture identity only after explicit USB discovery. An old
        # persisted numeric index alone is not permission to open a receiver.
        seen=session.get("sdr_seen_devices",[])
        matches=[d for d in seen if isinstance(d,dict) and d.get("index")==selected["index"]
                 and isinstance(d.get("serial"),str) and d["serial"]]
        if selected["enabled"] and len(matches)==1:
            session["sdr_capture_identity"] = matches[0]
        else:
            session.pop("sdr_capture_identity",None)
        return jsonify({**selected,"remembered":remember == "yes",
                        "note":"Receiver selection only; no SDR capture or radio control started"})

    @app.post("/settings/sdr/discover")
    def sdr_discover():
        if not coop_allowed():
            return jsonify(error="RTL-SDR discovery is restricted to local Catalog clients"), 403
        data = request.get_json(silent=True)
        token = session.get("live_radio_token", "")
        if not isinstance(data,dict) or not token or not secrets.compare_digest(token,str(data.get("token",""))):
            abort(403)
        from k6_rtlsdr_devices import enumerate_receivers
        try:
            devices = enumerate_receivers()
            # A fresh local, explicit discovery pins index+USB serial for
            # one signed browser session. Never persist that pin in settings.
            seen=[{"index":d["index"],"serial":d["serial"]}
                  for d in devices if type(d.get("index")) is int
                  and 0 <= d["index"] <= 15 and isinstance(d.get("serial"),str)
                  and 0 < len(d["serial"]) <= 100]
            session["sdr_seen_devices"]=seen
            selected=sdr_settings()
            pinned=[d for d in seen if d["index"]==selected["index"] and d["serial"]]
            if selected["enabled"] and len(pinned)==1:
                session["sdr_capture_identity"]=pinned[0]
            else:
                session.pop("sdr_capture_identity",None)
            return jsonify(devices=devices,opened=False,
                           note="USB discovery only; receivers may be in use by another program")
        except (RuntimeError,OSError) as exc:
            session.pop("sdr_seen_devices",None)
            session.pop("sdr_capture_identity",None)
            return jsonify(error=str(exc),devices=[],opened=False), 503

    @app.post("/settings/sdr/capture")
    def sdr_capture():
        # More restrictive than cooperative remote access: RF recordings are
        # never opened through a proxied/public Catalog endpoint.
        peer=request.remote_addr in ("127.0.0.1","::1")
        host=request.host.rsplit(":",1)[0].strip("[]").lower() in (
            "localhost","127.0.0.1","::1")
        if not peer or not host or not coop_allowed():
            return jsonify(error="RTL-SDR capture requires a local Catalog client"),403
        data=request.get_json(silent=True)
        token=session.get("live_radio_token","")
        if not isinstance(data,dict) or not token or not secrets.compare_digest(
                token,str(data.get("token",""))):
            abort(403)
        active=sdr_settings()
        pinned=session.get("sdr_capture_identity",{})
        if not active["enabled"] or not isinstance(pinned,dict) or (
                pinned.get("index")!=active["index"] or not pinned.get("serial")):
            return jsonify(error="Enable and explicitly rediscover the selected RTL-SDR first"),409
        if data.get("mode") not in ("preview","download"):
            return jsonify(error="Select a receive-only capture mode"),400
        from k6_rtlsdr_capture import validate,run_capture_child,receiver_lease_path
        try:
            center=data.get("center_hz")
            duration=data.get("duration_ms")
            validate(pinned["index"],pinned["serial"],center,duration)
            lock_path=receiver_lease_path(pinned["serial"])
            iq,report=run_capture_child(index=pinned["index"],serial=pinned["serial"],
                                        center_hz=center,duration_ms=duration,
                                        lock_path=lock_path)
        except ValueError as exc:
            return jsonify(error=str(exc)),400
        except RuntimeError as exc:
            return jsonify(error=str(exc)),503
        if data["mode"]=="preview":
            return jsonify(captured=True, report=report, no_server_storage=True)
        from flask import Response
        response=Response(iq,mimetype="application/octet-stream")
        response.headers["Content-Disposition"]='attachment; filename="flux-rtl-iq-u8.bin"'
        response.headers["Cache-Control"]="private, no-store, max-age=0"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-IQ-SHA256"]=report["sha256"]
        response.headers["X-IQ-Center-Hz"]=str(report["center_hz"])
        response.headers["X-IQ-Sample-Rate"]=str(report["sample_rate_hz"])
        return response

    @app.get("/")
    def index():
        try:
            repos = catalog.catalog()
        except ValueError as exc:
            repos = []
            flash(str(exc), "error")
        return render_template("index.html", repos=repos, catalog_themes=theme_library.list())

    def active_k6_target() -> str:
        from k6_radio_discovery import load_device_prefs
        s = radio_settings()
        prefs = load_device_prefs(app.config["device_settings_path"])
        rid = s.get("radio_id", "")
        saved_fam = prefs.get("families", {}).get(rid, "") if rid else ""
        if saved_fam in ("k6-fd6818", "k6-fd6818b"):
            return saved_fam
        return session.get("k6_chip_target", "k6-fd6818b")

    def profile_plan(selected, theme, tx_profile, iq=None):
        from k6_feature_packs import DEFAULT, resolve, DEFAULT_TX_PROFILE
        from k6_pack_policy import POLICY, validate, gate_environment
        from k6_targets import check_packs_for_target
        spec = json.loads(DEFAULT.read_text())
        policy = json.loads(POLICY.read_text())
        k6_target = active_k6_target()
        choices = {name: dict(item) for name, item in spec['packs'].items() if name != 'base'}
        if 'sotto' in choices:
            choices['sotto']['status'] = 'WIP — not ready for installation'
        for name in list(choices):
            if choices[name].get('status'):
                continue
            try:
                check_packs_for_target(k6_target, ['base', name])
            except ValueError as exc:
                choices[name]['status'] = f"Unavailable on {k6_target}: {exc}"
        try:
            if any(name not in choices or choices[name].get('status') for name in selected):
                raise ValueError('unknown or unsupported feature pack for active K6')
            check_packs_for_target(k6_target, selected or ['base'])
            validate(spec, policy)
            plan = resolve(spec, selected or ['base'], theme, tx_profile)
            from k6_flash_estimate import estimate
            from k6_pack_policy import storage_environment
            if iq is None: iq=False
            plan['iq']=iq
            result = {'ok': True, 'plan': plan, 'gates': {**gate_environment(plan, policy),**storage_environment(plan,iq=iq)}, 'estimate': estimate(plan)}
        except (ValueError, KeyError) as exc:
            result = {'ok': False, 'error': str(exc)}
        return choices, result

    @app.get("/profiles")
    @app.post("/profiles")
    def profiles():
        from k6_feature_packs import THEMES, DEFAULT_THEME, TX_PROFILES, DEFAULT_TX_PROFILE
        from k6_targets import load_targets
        all_targets = load_targets().get("targets", {})
        uv21_targets = {k: v for k, v in all_targets.items() if k.startswith("uv21")}
        selected = request.form.getlist('pack')
        theme = request.form.get('theme', DEFAULT_THEME)
        theme_name = request.form.get('theme_name', '')
        tx_profile = request.form.get('tx_profile', DEFAULT_TX_PROFILE)
        choices, result = profile_plan(selected, theme, tx_profile, (request.form.get('iq')=='1' if 'iq' in request.form else None))
        saved_themes = theme_library.list()
        matching_theme_index = next((i for i, item in enumerate(saved_themes)
                                     if item['token'] == theme and (not theme_name or item['name'] == theme_name)), -1)
        return render_template('profiles.html', choices=choices, result=result,
                               selected=selected, themes=THEMES, selected_theme=theme, selected_theme_name=theme_name,
                               saved_themes=saved_themes, matching_theme_index=matching_theme_index,
                               tx_profiles=TX_PROFILES, selected_tx_profile=tx_profile, selected_iq=result.get('plan',{}).get('iq',False),
                               uv21_targets=uv21_targets), (200 if result['ok'] else 400)

    @app.get("/themes")
    def themes_page():
        from k6_feature_packs import THEMES, THEME_EDITOR_PRESETS
        return render_template('themes.html', themes=THEMES, theme_editor_presets=THEME_EDITOR_PRESETS,
                               theme_splash_logos=theme_splash_preview_logos(),
                               theme_boot_splash=theme_boot_splash_bytes(),
                               live_radio_token=session.setdefault("live_radio_token", secrets.token_urlsafe(32)))

    # Preserve the existing form endpoint name for templates and callers.
    app.add_url_rule('/profiles', endpoint='plan_profile', view_func=profiles, methods=['POST'])

    @app.post("/themes/export")
    def export_theme():
        from flask import Response
        from k6_theme_package import pack, unpack
        try:
            token = request.form.get("theme", "")
            blob = pack(token, request.form.get('name', ''))
            unpack(blob)
            return Response(blob, mimetype="application/octet-stream",
                            headers={"Content-Disposition": "attachment; filename=flux-theme.fluxtheme"})
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.post("/themes/import")
    def import_theme():
        from k6_theme_package import unpack, migrate
        try:
            file = request.files.get("theme")
            if file is None: raise ValueError("choose a theme file")
            token, name = unpack(file.stream.read(8193), include_name=True)
            return jsonify(theme=migrate(token), name=name)
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.get("/themes/library")
    def list_saved_themes():
        try:
            return jsonify(themes=theme_library.list(), path=str(theme_library.path))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return jsonify(error=str(exc)), 500

    @app.post("/themes/library")
    def save_theme_to_disk():
        try:
            item = theme_library.save(request.form.get("name", ""), request.form.get("theme", ""),
                                      request.form.get("preview", ""))
            return jsonify(theme=item, path=str(theme_library.path))
        except (ValueError, TypeError) as exc:
            return jsonify(error=str(exc)), 400
        except OSError as exc:
            return jsonify(error=str(exc)), 500

    @app.delete("/themes/library")
    def delete_saved_theme():
        try:
            if not theme_library.delete(request.form.get("name", "")):
                return jsonify(error="saved theme was not found"), 404
            return jsonify(ok=True, path=str(theme_library.path))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return jsonify(error=str(exc)), 500

    @app.post("/profiles/preview")
    def preview_profile():
        from k6_feature_packs import DEFAULT_THEME, DEFAULT_TX_PROFILE
        _, result = profile_plan(request.form.getlist('pack'), request.form.get('theme', DEFAULT_THEME),
                                 request.form.get('tx_profile', DEFAULT_TX_PROFILE),(request.form.get('iq')=='1' if 'iq' in request.form else None))
        return jsonify(result), (200 if result['ok'] else 400)

    @app.post("/profiles/build")
    def build_profile():
        if os.name == "nt":
            flash("Firmware builds require Linux or WSL. Use a prebuilt starter on Windows.", "error")
            return redirect(url_for("profiles"))
        from k6_feature_packs import DEFAULT_THEME, DEFAULT_TX_PROFILE
        selected = request.form.getlist('pack')
        theme = request.form.get('theme', DEFAULT_THEME)
        theme_name = request.form.get('theme_name', '').strip()
        tx_profile = request.form.get('tx_profile', DEFAULT_TX_PROFILE)
        _, result = profile_plan(selected, theme, tx_profile, (request.form.get('iq')=='1' if 'iq' in request.form else None))
        if not result['ok']:
            abort(400)
        try:
            job_id = app.config['build_jobs'].start(selected, theme, tx_profile, theme_name, iq=result['plan']['iq'])
        except (ValueError, OSError) as exc:
            flash(str(exc), 'error')
            return redirect(url_for('profiles'))
        return redirect(url_for('build_status', job_id=job_id))

    def pending_recovery(job, port):
        if not port or not job.get('lock') or job['lock'].get('storage',{}).get('format')!=2:return []
        from k6_user_store_restore import pending_for_pack,BACKUP_DIR
        from k6_build_identity import image_build_id
        try:
            build=image_build_id((Path(job['output'])/job['lock']['firmware']['path']).read_bytes())
            return pending_for_pack(BACKUP_DIR,build,port)
        except (OSError,ValueError,KeyError):return []

    @app.get("/profiles/build/<job_id>")
    def build_status(job_id):
        try:
            job = app.config['build_jobs'].get(job_id)
        except KeyError:
            abort(404)
        token = session.setdefault('pack_radio_token', secrets.token_urlsafe(32))
        return render_template('build_status.html', job=job, radio_token=token, recoveries=pending_recovery(job,radio_settings()['port']), devices=serial_devices())

    @app.get("/profiles/build/<job_id>/download")
    def download_build(job_id):
        try:
            job = app.config['build_jobs'].get(job_id)
        except KeyError:
            abort(404)
        if job['state'] != 'success':
            abort(409, 'Build must finish successfully before downloading')
        from k6_pack_install import verify_pack, checked_file, PackError
        from k6_feature_packs import DEFAULT
        from k6_capability_receipt import verify
        from k6_pack_policy import POLICY, gate_environment, storage_environment
        from k6_feature_packs import resolve
        root = Path(job['output']).resolve()
        spec = json.loads(DEFAULT.read_text())
        try:
            lock = verify_pack(root, spec, require_attested=False)
            plan = resolve(spec, lock['packs'], lock['theme'], lock['tx_profile'])
            receipt = root / 'firmware.receipt.json'
            if not receipt.resolve().is_relative_to(root):
                raise ValueError('unsafe receipt path')
            firmware = checked_file(root, lock['firmware']['path'], lock['firmware']['sha256'])
            gates = {**gate_environment(plan, json.loads(POLICY.read_text())),
                     **(storage_environment(plan, iq=bool(lock.get('optional_services'))) if lock.get('storage') else {})}
            verify(json.loads(receipt.read_text()), firmware, plan, gates)
            names = {'pack.lock.json', 'firmware.receipt.json', lock['firmware']['path']}
            for mod in lock['modules']:
                names.update((mod['path'], (Path(mod['path']).parent / 'manifest.json').as_posix()))
            for field in ('theme_package', 'boot_splash'):
                if field in lock: names.add(lock[field]['path'])
            names.update(page['path'] for page in lock.get('storage', {}).get('system_pages', []))
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
                for name in sorted(names):
                    path = (root / name).resolve()
                    if not path.is_relative_to(root) or not path.is_file():
                        raise ValueError('unsafe build artifact')
                    z.write(path, 'pack/' + Path(name).as_posix())
                z.writestr('INSTALL.txt', 'Extract the entire ZIP. Use a matching Flux checkout and its Python dependencies.\n'
                    'Inspect: python tools/k6.py inspect /path/to/pack\n'
                    'Existing Flux radio: python tools/k6.py flash-install-pack /path/to/pack --port /dev/ttyUSB0 --yes\n'
                    'First installation: follow docs/manual/install.md and use starter-install.\n'
                    'On Windows replace the port with your COM port. OTA builds require your own module key.\n'
                    'Keep all system pages with this exact firmware; do not flash only the raw binary.\n')
                from k6_pack_readme import readme
                z.writestr('README.md', readme(lock))
            archive.seek(0)
        except (OSError, ValueError, KeyError, PackError) as exc:
            abort(409, f'Build package could not be verified: {exc}')
        name = 'flux-' + '-'.join(lock['packs']) + '-' + lock['tx_profile'] + '-' + job_id[:8] + '.zip'
        return send_file(archive, mimetype='application/zip', as_attachment=True, download_name=name)

    @app.post("/profiles/build/<job_id>/radio")
    def provision_profile(job_id):
        token = session.get('pack_radio_token')
        if not token or not secrets.compare_digest(token, request.form.get('token', '')):
            abort(403)
        action = request.form.get('action')
        if action not in ('flash', 'install', 'preview', 'theme', 'splash', 'flash-install'):
            abort(400)
        if action != 'preview' and request.form.get('confirm') != 'yes':
            flash('Confirm the write to the selected radio first.', 'error')
            return redirect(url_for('build_status', job_id=job_id))
        settings = radio_settings()
        if not settings['port']:
            flash('Set the USB serial port in Device settings first.', 'error')
            return redirect(url_for('settings_page', build=job_id))
        try:
            recovery=None
            if request.form.get('recovery'):
                job=app.config['build_jobs'].get(job_id)
                candidates=pending_recovery(job,settings['port'])
                recovery=next((p for p in candidates if p.name==request.form['recovery']),None)
                if recovery is None or action!='flash-install':raise ValueError('No matching pending recovery for this build and serial port.')
            radio_id = app.config['build_jobs'].start_radio(
                job_id, action, settings['port'], settings['key_file'],
                already_update=action in ('flash', 'flash-install') and request.form.get('mode') == 'update',
                theme_slot=None,recovery=recovery)
        except KeyError:
            abort(404)
        except (OSError, ValueError) as exc:
            flash(str(exc), 'error')
            return redirect(url_for('build_status', job_id=job_id))
        return redirect(url_for('profile_radio_status', job_id=job_id, radio_id=radio_id))

    @app.get("/profiles/build/<job_id>/radio/<radio_id>")
    def profile_radio_status(job_id, radio_id):
        try:
            operation = app.config['build_jobs'].get_radio(job_id, radio_id)
        except KeyError:
            abort(404)
        return render_template('pack_radio_status.html', job_id=job_id, operation=operation)

    @app.get("/guide/buttons")
    def button_guide():
        """Offline K6 keypad help, with screen-specific distinctions."""
        return render_template("button_guide.html")

    @app.get("/control")
    def radio_control():
        return render_template("radio_control.html", rigctld=app.config["rigctld_manager"].status(),
                               iq_live_enabled=os.environ.get("FLUX_CATALOG_IQ_LIVE_ENABLED") == "1")

    @app.after_request
    def no_cache_iq(response):
        if request.path.startswith("/control/iq/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/control/iq/analyze")
    def iq_analyze():
        """Local, opt-in offline analysis of an existing verified IQ pair."""
        import tempfile
        from k6_iq_view import analyze
        from k6_iq_fm_decode import CAPTURE_LIMIT
        if not coop_allowed():
            return jsonify(error="IQ analysis is restricted to local clients"), 403
        token = session.get("live_radio_token", "")
        if not token or not secrets.compare_digest(token, str(request.form.get("token", ""))):
            abort(403)
        if request.content_length is not None and request.content_length > CAPTURE_LIMIT + 2 * 1024 * 1024:
            return jsonify(error="IQ upload exceeds 10 MB"), 413
        try:
            source = request.files["capture"]
            report = request.files["report"]
            if not (isinstance(source.filename, str) and source.filename.lower().endswith(".npz")
                    and isinstance(report.filename, str) and report.filename.lower().endswith(".json")):
                raise ValueError("Choose a verified .npz and its matching .json report")
            blob = source.read(CAPTURE_LIMIT + 1)
            if len(blob) > CAPTURE_LIMIT:
                raise ValueError("IQ archive exceeds 8 MB")
            metadata = report.read(1024 * 1024 + 1)
            if len(metadata) > 1024 * 1024:
                raise ValueError("Capture report exceeds 1 MB")
            with tempfile.TemporaryDirectory(prefix="flux-iq-offline-") as directory:
                npz_path = Path(directory) / "capture.npz"
                report_path = Path(directory) / "capture.json"
                npz_path.write_bytes(blob)
                report_path.write_bytes(metadata)
                result = analyze(npz_path, report_path, fm=request.form.get("fm") == "yes")
            return jsonify(result)
        except (ValueError, TypeError, KeyError, IndexError, OSError, zipfile.BadZipFile) as exc:
            return jsonify(error=str(exc)), 400

    @app.post("/control/iq/job/<action>")
    def iq_capture_job(action):
        if action not in ("start", "status", "current", "recheck"):
            return jsonify(error="Unknown IQ capture operation"), 404
        if not coop_allowed():
            return jsonify(error="IQ capture is restricted to local clients"), 403
        data = request.get_json(silent=True)
        token = session.get("live_radio_token", "")
        if not isinstance(data, dict) or not token or not secrets.compare_digest(token, str(data.get("token", ""))):
            abort(403)
        jobs = app.config["iq_capture_jobs"]
        if action == "current":
            return jsonify(jobs.current(token))
        if action == "status":
            try: return jsonify(jobs.snapshot(token, data.get("id")))
            except KeyError: return jsonify(error="Unknown IQ capture job"), 404
        port = radio_settings()["port"]
        if not port: return jsonify(error="Set a serial port in Device settings first"), 400
        if action == "recheck":
            if data.get("confirm") != "recheck":
                return jsonify(error="Confirm the read-only RX standby recheck"), 400
            try: return jsonify(jobs.recheck(token, port))
            except RuntimeError as exc: return jsonify(error=str(exc)), 409
            except (OSError, ValueError) as exc: return jsonify(error=str(exc)), 502
        if os.environ.get("FLUX_CATALOG_IQ_LIVE_ENABLED") != "1":
            return jsonify(error="Live IQ capture is disabled on this Catalog host (FLUX_CATALOG_IQ_LIVE_ENABLED=1 required)"), 403
        if data.get("confirm") != "capture" or data.get("rx_only_ack") is not True:
            return jsonify(error="Confirm exclusive RX-only capture and possible device restart first"), 400
        manager = app.config["rigctld_manager"]
        if manager.status()["state"] != "stopped":
            return jsonify(error="Stop the Hamlib bridge manually before IQ capture"), 409
        try:
            return jsonify(jobs.start(owner=token,port=port,hz=data.get("hz"),
                                      ms=data.get("ms",1200),fm=data.get("fm",False))), 202
        except ValueError as exc: return jsonify(error=str(exc)), 400
        except RuntimeError as exc: return jsonify(error=str(exc)), 409

    @app.post("/control/api/<action>")
    def control_api(action):
        from k6_install import InstallError
        from k6_live import MODES
        from k6_radio_control import lcd_png
        if action not in ("status", "tune", "mode", "vfo", "key", "screenshot", "health", "capabilities"):
            return jsonify(error="Unknown radio control action"), 404
        if not coop_allowed():
            return jsonify(error="Radio control is restricted to local clients"), 403
        data = request.get_json(silent=True)
        token = session.get("live_radio_token", "")
        if not isinstance(data, dict) or not token or not secrets.compare_digest(
                token, str(data.get("token", ""))):
            abort(403)
        port = radio_settings()["port"]
        if not port:
            return jsonify(error="Select a serial device in Device settings"), 400
        if app.config["iq_capture_jobs"].unsafe_active():
            return jsonify(error="IQ capture is active or its return is unresolved; check IQ capture status"), 409
        try:
            if action == "status":
                operation = lambda link: link.status()
            elif action == "capabilities":
                operation = lambda link: link.capabilities()
            elif action == "health":
                operation = lambda link: link.health()
            elif action == "screenshot":
                operation = lambda link: lcd_png(link.screenshot())
            elif action == "tune":
                hz = data.get("hz")
                if type(hz) is not int or not (136000000 <= hz <= 174000000 or 400000000 <= hz <= 480000000) or hz % 10:
                    raise ValueError("Enter a supported VHF/UHF frequency at 10 Hz resolution")
                operation = lambda link: link.tune(hz)
            elif action == "mode":
                mode, wide = data.get("mode"), data.get("wide", False)
                if mode not in MODES or type(wide) is not bool:
                    raise ValueError("Choose a supported mode and bandwidth")
                operation = lambda link: link.set_mode(mode, wide)
            elif action == "vfo":
                index = data.get("index")
                if type(index) is not int or index not in (0, 1):
                    raise ValueError("Choose VFO A or B")
                operation = lambda link: link.select_vfo(index)
            else:
                key, long_press = data.get("key"), data.get("long", False)
                if not isinstance(key, str) or type(long_press) is not bool:
                    raise ValueError("Choose a key and press type")
                operation = lambda link: link.virtual_key(key, long=long_press)
            result = app.config["rigctld_manager"].with_link(port, operation)
            if action == "screenshot":
                response = app.response_class(result, mimetype="image/png")
                response.headers["Cache-Control"] = "no-store"
                return response
            return jsonify(result)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except BlockingIOError as exc:
            return jsonify(error=str(exc)), 409
        except (InstallError, OSError, RuntimeError) as exc:
            return jsonify(error=str(exc)), 502

    @app.post("/control/rigctld/<action>")
    def control_rigctld(action):
        if action not in ("status", "start", "stop"):
            return jsonify(error="Unknown rigctld action"), 404
        if not coop_allowed():
            return jsonify(error="Radio control is restricted to local clients"), 403
        data = request.get_json(silent=True)
        token = session.get("live_radio_token", "")
        if not isinstance(data, dict) or not token or not secrets.compare_digest(
                token, str(data.get("token", ""))):
            abort(403)
        manager = app.config["rigctld_manager"]
        if action == "status":
            return jsonify(manager.status())
        if action == "start" and app.config["iq_capture_jobs"].unsafe_active():
            return jsonify(error="IQ capture is active or unresolved. Recheck before starting Hamlib."), 409
        try:
            if action == "start":
                if data.get("confirm") != "start":
                    return jsonify(error="Confirm starting the local bridge"), 400
                port = radio_settings()["port"]
                if not port:
                    return jsonify(error="Choose a serial device first"), 400
                return jsonify(manager.start(port, data.get("listen_port", 4533)))
            if data.get("confirm") != "stop":
                return jsonify(error="Confirm stopping the bridge"), 400
            return jsonify(manager.stop())
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except RuntimeError as exc:
            return jsonify(error=str(exc)), 409

    @app.get("/radio")
    def radio():
        return render_template("radio.html", inventory=None, action_result=None)

    @app.post("/radio")
    def inspect_radio():
        try:
            command = cable_command("status", "--legacy") if request.form.get("legacy") == "1" else cable_command("status")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))
        settings = radio_settings()
        port, key_file = settings["port"], settings["key_file"]
        # A managed Hamlib session already owns the same serial cable.
        # Read-only library inventory must share that LiveLink under the
        # rig's own mutex, never start a competing installer process.
        manager = app.config["rigctld_manager"]
        managed = manager.status()
        if request.form.get("legacy") == "1" and managed["state"] in ("running", "starting", "stopping"):
            return render_template("radio.html",inventory=None,port=port,key_file=key_file,
                action_result={"ok":False,"output":
                    "Stop the Catalog Hamlib bridge before starting an independent legacy cable session."}),409
        if request.form.get("legacy") != "1" and managed["state"] in ("running", "starting", "stopping"):
            from types import SimpleNamespace
            from k6_install import InstallError, report_library
            lines = []
            try:
                def inventory_over_managed_link(link):
                    link.status()  # reject inactive/nonresponsive firmware
                    report_library(link, lines.append, live=True)
                manager.with_link(port, inventory_over_managed_link)
                result = SimpleNamespace(returncode=0, stdout="\n".join(lines), stderr="")
            except (InstallError, BlockingIOError, OSError, RuntimeError, ValueError) as exc:
                result = SimpleNamespace(returncode=1, stdout="", stderr=str(exc))
        else:
            try:
                result = subprocess.run(command, text=True, capture_output=True, timeout=60)
            except subprocess.TimeoutExpired as exc:
                output = (exc.stdout or "") + "\nRadio status timed out after 60 seconds."
                return render_template("radio.html", inventory={"ok": False, "output": output,
                                         "slots": [], "protocol": 0}, port=port, key_file=key_file,
                                       action_result=None), 504
        output = result.stdout + ("\n" + result.stderr if result.stderr else "")
        protocol_match = re.search(r"(?:cable session|live serial, storage protocol) (\d+)", result.stdout)
        protocol = int(protocol_match.group(1)) if protocol_match else 0
        slots = []
        storage = None
        for line in result.stdout.splitlines():
            if line.startswith("KUL2 usage: "):
                try:
                    storage=json.loads(line.removeprefix("KUL2 usage: "))
                except ValueError:
                    pass
        pattern = re.compile(r"^slot\s+(\d+)\s+(page|cards|module|theme|protected|unknown)\s+(.+?)\s+(\d+)\s+B code, serial (\d+)$")
        for line in result.stdout.splitlines():
            match = pattern.search(line.strip())
            if not match:
                continue
            slot, kind, name, size, serial = match.groups()
            if kind == "module" and int(slot) not in (*range(9), *range(16, 32)):
                kind = "protected"
            slots.append({"slot": int(slot), "kind": kind, "name": name.strip(),
                          "size": int(size), "serial": int(serial)})
        slots, leftover = classify_inventory(slots)
        repos = catalog.catalog() if result.returncode == 0 else []
        for slot in slots:
            slot["source"] = None
            if slot["kind"] != "module":
                continue
            for repo in repos:
                if not repo.get("bundle"):
                    continue
                if any(m["name"].casefold() == slot["name"].casefold()
                       for m in repo["bundle"]["modules"]):
                    slot["source"] = {"id": repo["id"], "title": repo["title"]}
                    break
        return render_template("radio.html", inventory={"ok": result.returncode == 0,
                               "output": output, "slots": slots, "leftover": leftover, "storage": storage, "protocol": protocol, "legacy": request.form.get("legacy")=="1"}, port=port,
                               key_file=key_file, action_result=None)

    @app.post("/radio/cleanup")
    def cleanup_radio():
        from types import SimpleNamespace
        from k6_catalog_refresh import plan_refresh, apply_refresh
        from k6_install import InstallError, Serials, open_port
        from k6_live import LiveLink
        from k6_port_lock import serial_lock
        if not coop_allowed():
            abort(403)
        token = session.get("live_radio_token", "")
        if not token or not secrets.compare_digest(token, request.form.get("token", "")):
            abort(403)
        mode = request.form.get("mode", "preview")
        if mode not in ("preview", "apply"):
            abort(400)
        settings = radio_settings()
        port, key_file = settings["port"], settings["key_file"]
        if not port:
            flash("Select a serial port first.", "error")
            return redirect(url_for("settings_page"))
        experimental = request.form.get("experimental") == "yes"
        expected = session.pop("cleanup_preview", None)
        if mode == "apply":
            if (not expected or expected["port"] != port
                or expected["experimental"] != experimental
                or not secrets.compare_digest(expected["fingerprint"], request.form.get("fingerprint", ""))):
                abort(400)
        try:
            repos = catalog.catalog()
            with serial_lock(port, operation="library cleanup"), open_port(SimpleNamespace(port=port)) as serial:
                link = LiveLink(serial)
                if mode == "preview":
                    rows, plan, _, fingerprint = plan_refresh(link, repos, ROOT, key_file, experimental)
                    session["cleanup_preview"] = dict(port=port, experimental=experimental, fingerprint=fingerprint)
                    return render_template("radio.html", inventory=None, action_result=None,
                        cleanup=dict(rows=rows, count=len(plan), fingerprint=fingerprint, experimental=experimental))
                completed = apply_refresh(link, repos, ROOT, key_file, experimental,
                                          expected["fingerprint"], Serials())
            return render_template("radio.html", inventory=None,
                action_result={"ok": True, "output": f"Refreshed {len(completed)} module(s). Read the library to verify the list."})
        except (InstallError, OSError, ValueError, RuntimeError) as exc:
            return render_template("radio.html", inventory=None,
                action_result={"ok": False, "output": str(exc)}), 409

    @app.post("/radio/remove-theme")
    def erase_radio_theme():
        try:
            slot = int(request.form.get("slot", ""))
            if not (0 <= slot <= 8 or 16 <= slot <= 31):
                abort(400)
            command = cable_command("remove-theme", str(slot), "--yes")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("radio"))
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            return render_template("radio.html", inventory=None, action_result={
                "ok": False, "output": "Theme removal timed out; inspect the radio before retrying."}), 504
        return render_template("radio.html", inventory=None, action_result={
            "ok": result.returncode == 0, "output": result.stdout + "\n" + result.stderr}), (200 if result.returncode == 0 else 500)

    @app.post("/themes/catalog/add")
    def add_catalog_theme():
        from k6_theme_package import unpack
        try:
            file = request.files.get("theme")
            if file is None:
                raise ValueError("Choose a .fluxtheme package")
            token, name = unpack(file.stream.read(8193), include_name=True)
            theme_library.save(request.form.get("name", "").strip() or name or "Imported theme", token)
            flash("Added theme to the catalog.", "success")
        except (ValueError, OSError) as exc:
            flash(str(exc), "error")
        return redirect(url_for("index") + "#themes")

    @app.post("/themes/catalog/install")
    def install_catalog_theme():
        import tempfile
        from k6_theme_package import pack
        name = request.form.get("name", "")
        item = next((item for item in theme_library.list() if item["name"] == name), None)
        if item is None:
            abort(404)
        try:
            with tempfile.NamedTemporaryFile(suffix=".fluxtheme") as file:
                file.write(pack(item["token"], name))
                file.flush()
                command = cable_command("install-theme", file.name, "--yes")
                result = subprocess.run(command, text=True, capture_output=True, timeout=300)
        except (ValueError, OSError) as exc:
            flash(str(exc), "error")
            return redirect(url_for("index") + "#themes")
        except subprocess.TimeoutExpired:
            flash("Theme install timed out; inspect My Radio before retrying.", "error")
            return redirect(url_for("radio"))
        return render_template("radio.html", inventory=None, action_result={
            "ok": result.returncode == 0, "output": result.stdout + "\n" + result.stderr}), (200 if result.returncode == 0 else 500)

    @app.post("/radio/remove")
    def erase_radio_slot():
        action = request.form.get("action", "single")
        if action not in ("single", "selected", "all"):
            abort(400)
        if action == "all":
            args = ("remove-slots", "--all-modules", "--yes")
        else:
            raw_slots = request.form.getlist("slot")
            if action == "single" and len(raw_slots) != 1:
                abort(400)
            if action == "selected" and not raw_slots:
                abort(400)
            try:
                slots = [int(value) for value in raw_slots]
            except ValueError:
                abort(400)
            if len(set(slots)) != len(slots) or any(not (0 <= slot <= 8 or 16 <= slot <= 31) for slot in slots):
                abort(400)
            args = ("remove-slots", ",".join(map(str, slots)), "--yes")
        try:
            command = cable_command(*args, *(["--legacy"] if request.form.get("legacy")=="1" else []))
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))
        settings = radio_settings()
        port, key_file = settings["port"], settings["key_file"]
        try:
            result = subprocess.run(command, text=True, capture_output=True,
                                    timeout=900 if action == "all" else 300)
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or "") + "\nModule removal timed out. Reconnect and inspect the radio before retrying."
            return render_template("radio.html", inventory=None, port=port, key_file=key_file,
                                   action_result={"ok": False, "output": output}), 504
        output = result.stdout + ("\n" + result.stderr if result.stderr else "")
        return render_template("radio.html", inventory=None, port=port, key_file=key_file,
                               action_result={"ok": result.returncode == 0, "output": output}), (
                                   200 if result.returncode == 0 else 500)

    @app.post("/radio/clean-leftovers")
    def clean_radio_leftovers():
        """Remove only audio-like 16 KiB pre-Flux leftovers; the tool backs up and journals first."""
        try:
            command = cable_command("clean-library", "--yes")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))
        settings = radio_settings()
        port, key_file = settings["port"], settings["key_file"]
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=1800)
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or "") + ("\nLibrary cleanup timed out. Leave the radio on and run "
                                           "k6_install.py clean-library --recover with the journal it printed.")
            return render_template("radio.html", inventory=None, port=port, key_file=key_file,
                                   action_result={"ok": False, "output": output}), 504
        output = result.stdout + ("\n" + result.stderr if result.stderr else "")
        return render_template("radio.html", inventory=None, port=port, key_file=key_file,
                               action_result={"ok": result.returncode == 0, "output": output}), (
                                   200 if result.returncode == 0 else 500)

    @app.post("/sources")
    def add_source():
        source = request.form.get("source", "").strip()
        ref = request.form.get("ref", "").strip() or None
        try:
            entry = catalog.add(source, ref)
            flash(f"Added {entry['id']}.", "success")
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            flash(str(exc), "error")
        return redirect(url_for("index"))

    @app.post("/refresh")
    def refresh_all():
        for entry in catalog.sources():
            try:
                catalog.repo(entry, refresh=True)
            except (OSError, RuntimeError, ValueError) as exc:
                flash(f"{entry.get('id')}: {exc}", "error")
        flash("Catalog refresh finished.", "success")
        return redirect(url_for("index"))

    @app.get("/repo/<repo_id>")
    def detail(repo_id):
        try:
            repo = catalog.by_id(repo_id)
        except KeyError:
            abort(404)
        return render_template("detail.html", repo=repo, result=None)

    @app.post("/repo/<repo_id>/install")
    def install(repo_id):
        try:
            repo = catalog.by_id(repo_id)
        except KeyError:
            abort(404)
        if not repo.get("bundle"):
            flash("This project has no installable module package.", "error")
            return redirect(url_for("detail", repo_id=repo_id))
        try:
            flags = catalog_install_flags(repo, request.form.get("experimental") == "yes")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("detail", repo_id=repo_id))
        try:
            command = cable_command("load", str(repo["bundle"]["path"]), *flags, *(["--legacy"] if request.form.get("legacy")=="1" else []))
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("settings_page"))
        port = radio_settings()["port"]
        if request.form.get("verify") == "yes":
            command.append("--verify")
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=240)
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or "") + "\nInstaller timed out after 240 seconds."
            return render_template("detail.html", repo=repo,
                                   result={"ok": False, "output": output,
                                           "returncode": "timeout"}), 504
        output = result.stdout + ("\n" + result.stderr if result.stderr else "")
        return render_template("detail.html", repo=repo,
                               result={"ok": result.returncode == 0, "output": output,
                                       "returncode": result.returncode}), (500 if result.returncode else 200)

    @app.get("/repo/<repo_id>/file/<path:filename>")
    def repo_file(repo_id, filename):
        try:
            repo = catalog.by_id(repo_id)
        except KeyError:
            abort(404)
        root = Path(repo["path"]).resolve()
        target = (root / filename).resolve()
        allowed = set()
        for image in repo['screenshots']:
            src = image['src']
            parsed = urlparse(src)
            if not parsed.scheme and not parsed.netloc and not src.startswith('/'):
                allowed.add((root / Path(repo.get('readme_file', '')).parent / src).resolve())
        if (root not in target.parents or not target.is_file() or target not in allowed
                or any(part.startswith('.') for part in Path(filename).parts)
                or any(part.startswith('.') for part in target.relative_to(root).parts)
                or target.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.gif', '.webp'}):
            abort(404)
        return send_from_directory(root, filename)

    @app.context_processor
    def helpers():
        def screenshot_url(repo, src):
            prefix = sim_shot_prefix(src)
            if prefix:
                slug = src.partition(':')[2]
                image = f"{slug}{SIM_SHOTS[prefix][0]}"
                if (re.fullmatch(r'[a-z0-9_-]+', slug) and
                        Path(repo['path']).resolve().parent == (ROOT/'local-modules').resolve() and
                        Path(repo['path']).name == slug and
                        (TEMPLATES/'static'/'module-shots'/image).is_file()):
                    return url_for('static', filename=f'module-shots/{image}')
                return ''
            parsed = urlparse(src)
            if parsed.scheme == "https":
                return src
            if parsed.scheme or src.startswith("/"):
                return ""
            clean = (Path(repo["readme_file"]).parent / src).as_posix()
            return url_for("repo_file", repo_id=repo["id"], filename=clean)
        def screenshot_label(src, default):
            return {'sim-run': 'EMULATOR · MODULE RUNNING',
                    'sim-catalog': 'SIMULATED ON-RADIO CATALOG'}.get(sim_shot_prefix(src) or '', default)
        return {"screenshot_url": screenshot_url, "screenshot_label": screenshot_label}

    return app


def print_repo(repo: dict) -> None:
    print(f"{repo['id']}  {repo['title']}")
    print(f"  {repo['summary']}")
    print(f"  status: {repo.get('status_label', 'Unreviewed')}")
    if repo.get("native_flux"):
        print("  origin: Flux native")
    if repo.get("blocked_reason"):
        print(f"  blocked: {repo['blocked_reason']}")
    if repo.get("required_packs"):
        print("  requires: " + ", ".join(repo["required_packs"]))
    print(f"  source: {repo['source']}  commit: {repo['commit'][:12]}")
    if repo.get("bundle"):
        for module in repo["bundle"]["modules"]:
            print(f"  {module['kind']} slot {module['slot']}: {module['name']} (API {module['level']})")
    elif not repo.get("error"):
        print("  no installable bundle found")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config())
    parser.add_argument("--cache", type=Path, default=default_cache())
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="add a Git URL or local repo")
    add.add_argument("source")
    add.add_argument("--ref", help="branch or tag to follow")
    remove = sub.add_parser("remove", help="remove a repository from the catalog")
    remove.add_argument("repo_id")
    listing = sub.add_parser("list", help="list catalog repos and installable modules")
    listing.add_argument("--refresh", action="store_true")
    show = sub.add_parser("show", help="show one repository's README metadata and screenshots")
    show.add_argument("repo_id")
    show.add_argument("--refresh", action="store_true")
    refresh = sub.add_parser("refresh", help="fetch the latest commits")
    refresh.add_argument("repo_id", nargs="?")
    serve = sub.add_parser("serve", help="start the local Flask catalog")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=5055)
    serve.add_argument("--debug", action="store_true")
    install = sub.add_parser("install", help="install a repository's format-1 bundle")
    install.add_argument("repo_id")
    install.add_argument("--port", required=True)
    install.add_argument("--key-file")
    install.add_argument("--verify", action="store_true")
    install.add_argument("--legacy",action="store_true",help="explicitly use rebooting legacy loader")
    install.add_argument("--experimental", action="store_true", help="acknowledge experimental module limitations")
    args = parser.parse_args(argv)
    store = ModuleStore(args.config, args.cache)
    try:
        if args.command == "add":
            entry = store.add(args.source, args.ref)
            print(f"Added {entry['id']}: {entry['source']}")
        elif args.command == "remove":
            if not store.remove(args.repo_id):
                parser.error(f"no repository with id {args.repo_id!r}")
            print(f"Removed {args.repo_id} from the catalog (cached checkout retained).")
        elif args.command == "list":
            from flux_catalog_filter import load_filtered_catalog
            caps_arg = getattr(args, "caps", None)
            avail_caps = {c.strip().upper() for c in caps_arg.split(",") if c.strip()} if caps_arg else None
            if avail_caps is not None:
                _ = load_filtered_catalog(Path(store.config), avail_caps)
                meta = store.local_policy().get("local_metadata", {})
                allowed = set(filter_local_metadata_ids := set(load_filtered_catalog(Path(store.config), avail_caps).keys()))
                for entry in store.sources():
                    repo = store.repo(entry, refresh=args.refresh)
                    if repo.get("id") in allowed or repo.get("name") in allowed or not meta:
                        print_repo(repo)
            else:
                for entry in store.sources():
                    repo = store.repo(entry, refresh=args.refresh)
                    print_repo(repo)
        elif args.command == "show":
            repo = store.by_id(args.repo_id, refresh=args.refresh)
            print_repo(repo)
            print("\nREADME preview:\n")
            print("\n".join(repo["readme"].splitlines()[:80]))
            if repo["screenshots"]:
                print("\nScreenshots:")
                for image in repo["screenshots"]:
                    print(f"  {image['alt']}: {image['src']}")
        elif args.command == "refresh":
            entries = store.sources()
            chosen = [e for e in entries if args.repo_id is None or e["id"] == args.repo_id]
            if not chosen:
                parser.error(f"no repository with id {args.repo_id!r}")
            for entry in chosen:
                print_repo(store.repo(entry, refresh=True))
        elif args.command == "serve":
            app = create_app(store)
            app.run(host=args.host, port=args.port, debug=args.debug)
        elif args.command == "install":
            repo = store.by_id(args.repo_id)
            if not repo.get("bundle"):
                raise ValueError("repository has no installable format-1 module bundle")
            command = [sys.executable, str(ROOT / "tools" / "k6_install.py"),
                       "--port", args.port]
            if args.key_file:
                command += ["--key-file", args.key_file]
            command += ["load", str(repo["bundle"]["path"]), *catalog_install_flags(repo, args.experimental)]
            if args.verify:
                command.append("--verify")
            if args.legacy:
                command.append("--legacy")
            return subprocess.run(command).returncode
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"k6-store: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
