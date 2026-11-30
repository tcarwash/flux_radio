"""Versioned signed resource trailer for Flux K6 native modules (ABI-1).

K6RS v1 lives in the last 16 *code* bytes (inside the signed K6M image).
Absent trailer is legacy/undeclared; it is NOT proof of zero RAM use.
Memory budget conservatively includes 24 B K6M envelope and 1040 B
host LCD callback stack, plus the 24 B automatic-slot identity marker.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

MAGIC = b"K6RS"
FORMAT = "<4sBBHH6s"
TRAILER_BYTES = struct.calcsize(FORMAT)
HOST_LCD_STACK = 1040
ENVELOPE_BYTES = 24
AUTO_SLOT_MARKER_BYTES = 24
WORKSPACE_BYTES = 4080  # One reserved 4096-byte NOR sector minus 16-byte header.
SPI_WORKSPACE_API = 32


def requirements_from_source(src):
    text = Path(src).read_text()
    result = {}
    for key, name in (("K6_MODULE_RAM_SCRATCH", "ram_scratch_bytes"),
                      ("K6_MODULE_SPI_WORKSPACE", "spi_workspace_bytes")):
        hits = re.findall(r"^\s*#\s*define\s+" + key + r"\s+(\d+)\s*(?://[^\n]*)?$", text, re.M)
        if len(hits) > 1:
            raise ValueError(f"duplicate {key} declaration")
        result[name] = int(hits[0]) if hits else 0
    return validate(result)


def validate(raw):
    if not isinstance(raw, dict) or set(raw) != {"ram_scratch_bytes", "spi_workspace_bytes"}:
        raise ValueError("module resources require exactly RAM and SPI byte counts")
    ram = raw["ram_scratch_bytes"]
    spi = raw["spi_workspace_bytes"]
    if type(ram) is not int or not 0 <= ram <= 65535:
        raise ValueError("invalid RAM scratch byte declaration")
    if type(spi) is not int or not 0 <= spi <= WORKSPACE_BYTES:
        raise ValueError("invalid SPI workspace byte declaration")
    return dict(ram_scratch_bytes=ram, spi_workspace_bytes=spi)


def encode(raw):
    req = validate(raw)
    return struct.pack(FORMAT, MAGIC, 1, 0,
                       req["ram_scratch_bytes"], req["spi_workspace_bytes"], b"\0"*6)


def decode(code):
    if len(code) < TRAILER_BYTES or code[-TRAILER_BYTES:-TRAILER_BYTES+4] != MAGIC:
        return None
    magic,version,flags,ram,spi,reserved = struct.unpack(FORMAT, code[-TRAILER_BYTES:])
    if magic != MAGIC or version != 1 or flags != 0 or reserved != b"\0"*6:
        raise ValueError("malformed K6RS module resource trailer")
    return validate(dict(ram_scratch_bytes=ram, spi_workspace_bytes=spi))


def attach(code, req):
    if decode(code) is not None:
        raise ValueError("module already has a resource trailer")
    return code + encode(req)


def check_fit(req, code_bytes, arena_bytes, *, automatic=False, api_level=None):
    req = validate(req)
    if type(code_bytes) is not int or code_bytes < 1 or type(arena_bytes) is not int or arena_bytes < 1:
        raise ValueError("invalid module code/arena size")
    if automatic:
        code_bytes += AUTO_SLOT_MARKER_BYTES
    scratch_start = (ENVELOPE_BYTES + code_bytes + 3) & ~3
    scratch = arena_bytes - scratch_start - HOST_LCD_STACK
    if req["ram_scratch_bytes"] > scratch:
        raise ValueError(f"module needs {req['ram_scratch_bytes']} B RAM scratch; only {max(0,scratch)} B available")
    if req["spi_workspace_bytes"] and (type(api_level) is not int or api_level < SPI_WORKSPACE_API):
        raise ValueError(f"module needs SPI workspace service API {SPI_WORKSPACE_API}")
    return scratch


def manifest_match(entry, code):
    trailer = decode(code)
    declared = entry.get("resources")
    if declared is None:
        if trailer is not None:
            raise ValueError("signed module declares resources absent from manifest")
        return None
    req = validate(declared)
    if trailer != req:
        raise ValueError("module manifest resources differ from signed K6RS declaration")
    if req["spi_workspace_bytes"] and "level" in entry and (
        type(entry["level"]) is not int or entry["level"] < SPI_WORKSPACE_API):
        raise ValueError("SPI workspace declaration requires module API level 32")
    return req
