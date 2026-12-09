"""Display-only workbench: invoke the shared C renderer, not a Python layout clone.

Synthetic profiles are never accepted by the firmware emulator or flasher.
The host SVG adapter approximates fonts; it does not emulate a physical LCD.
"""
from __future__ import annotations
import ctypes as C
from functools import lru_cache
from threading import RLock
from html import escape
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "radios/profiles/devices.json"
FORMATS = {"mono1": 1, "gray4": 2, "rgb565": 3}
BITS = {"mono1": 1, "gray4": 4, "rgb565": 16}
RGB_THEMES = {"flux-dark":0,"amber":1,"arctic":2,"contrast":3}
_THEME_RENDER_LOCK = RLock()  # C runtime's selected theme is process-local
SERVICES = {"display", "input", "rf", "audio", "storage"}
STATUS = {"idle": ("IDLE FM", 1), "rx": ("RX FM", 6),
          "tx-preview": ("TX PREVIEW", 7), "warning": ("WARNING", 8)}


def load_profiles(path=MANIFEST):
    data = json.loads(Path(path).read_text())
    if data.get("schema") != 1 or not isinstance(data.get("devices"), list):
        raise ValueError("unsupported device profile schema")
    profiles = {}
    for p in data["devices"]:
        key, d = p["id"], p["display"]
        if not re.fullmatch(r"[a-z0-9-]{1,64}", key) or key in profiles:
            raise ValueError("invalid or duplicate profile identity")
        if d["format"] not in FORMATS or any(type(d[n]) is not int for n in ("width","height","cell_w","cell_h")):
            raise ValueError("invalid display format or geometry")
        if not (1 <= d["cell_w"] <= 64 and 1 <= d["cell_h"] <= 64 and
                12*d["cell_w"] <= d["width"] <= 1024 and
                5*d["cell_h"] <= d["height"] <= 1024):
            raise ValueError("display outside preview bounds")
        if set(p["services"]) != SERVICES or not set(p["services"].values()) <= {"available","simulated","unknown","unavailable","emulated","simulated-blank"}:
            raise ValueError("invalid service capabilities")
        if p["evidence"] in ("synthetic", "upstream-reference"):
            if p["execution"] != "display-preview" or p["services"] != {
                    "display":"simulated","input":"simulated","rf":"unavailable",
                    "audio":"unavailable","storage":"unavailable"}:
                raise ValueError("synthetic/reference profiles must be display-only")
            if p["evidence"] == "upstream-reference" and (key != "uv21-at32f421-reference" or d != {"width":128,"height":160,"format":"rgb565","cell_w":6,"cell_h":10}):
                raise ValueError("unrecognized upstream reference geometry")
        elif key == "k6-fd6818":
            # This is the physically verified original K6. Shared preview
            # geometry must not be mistaken for the actual Flux UI's pixels.
            assert_mono={"width":128,"height":64,"format":"mono1","cell_w":6,"cell_h":10}
            assert_services={key:"available" for key in SERVICES}
            if p["evidence"] != "physical-k6-fd6818" or p["execution"] != "k6-emulator" or d != assert_mono or p["services"] != assert_services:
                raise ValueError("original FD6818 physical profile mismatch")
        elif p["evidence"] == "hardware-validated":
            if key != "uv21" or p["execution"] != "uv21-emulator" or d != {"width":128,"height":160,"format":"rgb565","cell_w":6,"cell_h":10} or p["services"] != {"display":"emulated","input":"emulated","rf":"emulated","audio":"emulated","storage":"simulated-blank"}:
                raise ValueError("unrecognized UV-21 physical capability profile")
        elif (key, p["evidence"], p["execution"]) != ("k6-fd6818b","established-display","k6-emulator"):
            raise ValueError("unrecognized hardware evidence")
        elif d != {"width":128,"height":64,"format":"mono1","cell_w":6,"cell_h":10}:
            raise ValueError("K6 legacy display geometry mismatch")
        profiles[key] = p
    return profiles


class Caps(C.Structure):
    _fields_ = [("width", C.c_uint16), ("height", C.c_uint16),
                ("format", C.c_uint8), ("cell_w", C.c_uint8), ("cell_h", C.c_uint8)]


class Rect(C.Structure):
    _fields_ = [(k,C.c_uint16) for k in ("x","y","w","h")]


Fill = C.CFUNCTYPE(None,C.c_void_p,Rect,C.c_uint16)
Text = C.CFUNCTYPE(None,C.c_void_p,Rect,C.c_char_p,C.c_uint16,C.c_uint16)
Present = C.CFUNCTYPE(C.c_int,C.c_void_p)
ScaledText = C.CFUNCTYPE(None,C.c_void_p,Rect,C.c_char_p,C.c_uint16,C.c_uint16,C.c_uint8)


class Layout(C.Structure):
    _fields_ = [("kind", C.c_int)] + [(k,Rect) for k in ("header","primary","secondary","detail","footer")]


class Ops(C.Structure):
    _fields_ = [("ctx",C.c_void_p),("fill",Fill),("text",Text),("present",Present)]


class View(C.Structure):
    _fields_ = [(n,C.c_char_p) for n in ("header","primary","secondary","detail","footer")] + [
        ("active_secondary",C.c_uint8),("status_role",C.c_int)]


class Refresh(C.Structure):
    _fields_ = [("caps",Caps),("rows",C.c_uint16),("bands",C.c_uint16),
                ("cursor",C.c_uint16),("pending",C.c_uint16),("dirty",C.c_uint8*32)]


class RefreshResult(C.Structure):
    _fields_ = [("tiles",C.c_uint16),("overrun",C.c_uint8),("error",C.c_int),
                ("elapsed_us",C.c_uint32)]


RefreshClock = C.CFUNCTYPE(C.c_uint32,C.c_void_p)
RefreshTile = C.CFUNCTYPE(C.c_int,C.c_void_p,Rect)


class SessionEvent(C.Structure):
    _fields_ = [(k,C.c_uint32) for k in ("event","hz","epoch","held_mask")]


class ScheduleResult(C.Structure):
    _fields_ = [(k,C.c_uint32) for k in (
        "elapsed_us","audio_jobs","audio_misses","audio_response_us",
        "input_jobs","input_misses","input_response_us","rf_bins",
        "lcd_tiles","pending_tiles","idle_us","overruns","rf_sweeps")]


class ResourcePlan(C.Structure):
    _fields_ = [(k,C.c_uint32) for k in ("tile_bytes","trace_bytes","history_bytes","free_bytes")] + [
        ("tile_rows",C.c_uint16),("history_rows",C.c_uint16),
        ("display_ok",C.c_uint8),("sweep_ok",C.c_uint8)]


class Spectrum(C.Structure):
    _fields_ = [("bins", C.POINTER(C.c_uint8)), ("count", C.c_uint16)]


class Waterfall(C.Structure):
    _fields_ = [("data", C.POINTER(C.c_uint8))] + [(k,C.c_uint16) for k in ("bins","rows","stride","head")] + [("bytes",C.c_uint32)]


class Dashboard(C.Structure):
    _fields_ = [("status",View),("spectrum",C.POINTER(Spectrum)),("waterfall",C.POINTER(Waterfall)),
                ("meter_level",C.c_uint8),("meter_valid",C.c_uint8)]


class SignalLayout(C.Structure):
    _fields_ = [(k,Rect) for k in ("meter","spectrum","waterfall")]


@lru_cache(maxsize=1)
def renderer():
    # Compile only trusted checked-in sources, never input from a request.
    # The loaded object survives unlink on the Linux workbench host.
    with tempfile.TemporaryDirectory(prefix="flux-preview-") as directory:
        lib = Path(directory) / "display.so"
        subprocess.run(["cc","-std=c99","-O2","-fPIC","-shared","-Wall","-Wextra","-Werror",
                        "-DFLUX_ENABLE_RGB565_THEMES",
                        str(ROOT/"c/common/flux_theme.c"),
                        str(ROOT/"c/common/flux_display.c"),str(ROOT/"c/common/flux_widgets.c"),str(ROOT/"c/common/flux_refresh.c"),str(ROOT/"radios/virtual/preview_rf.c"),str(ROOT/"c/common/flux_resources.c"),str(ROOT/"c/common/flux_scheduler.c"),str(ROOT/"radios/virtual/schedule_lab.c"),str(ROOT/"radios/virtual/session_lab.c"),"-o",str(lib)],
                       check=True, capture_output=True, timeout=20)
        dll = C.CDLL(str(lib))
    dll.flux_session_lab.argtypes = [C.c_uint,C.POINTER(SessionEvent),C.c_uint]
    dll.flux_session_lab.restype = C.c_int
    dll.flux_schedule_lab.argtypes = [C.POINTER(Caps),C.c_uint32,C.c_uint32,C.c_uint32,C.c_uint16,C.c_uint,C.c_uint,C.POINTER(ScheduleResult)]
    dll.flux_schedule_lab.restype = C.c_int
    dll.flux_resource_plan.argtypes = [C.c_uint32,C.c_uint32,C.c_uint16,C.c_uint16,C.c_uint16,C.c_uint,C.POINTER(ResourcePlan)]
    dll.flux_resource_plan.restype = C.c_int
    dll.flux_virtual_preview_row.argtypes = [C.c_uint32,C.c_uint,C.POINTER(C.c_uint8),C.c_uint16,C.c_uint32,C.c_uint32,C.c_uint32,C.c_uint]
    dll.flux_virtual_preview_row.restype = C.c_int
    dll.flux_theme_select.argtypes = [C.c_uint]
    dll.flux_theme_select.restype = C.c_int
    dll.flux_theme_current.restype = C.c_uint
    dll.flux_display_status.argtypes = [C.POINTER(Caps),C.POINTER(Ops),C.POINTER(View)]
    dll.flux_display_status.restype = C.c_int
    dll.flux_display_layout.argtypes = [C.POINTER(Caps),C.POINTER(Layout)]
    dll.flux_display_layout.restype = C.c_int
    dll.flux_dashboard_draw.argtypes = [C.POINTER(Caps),C.POINTER(Ops),ScaledText,C.POINTER(Dashboard)]
    dll.flux_dashboard_draw.restype = C.c_int
    dll.flux_signal_layout.argtypes = [C.POINTER(Caps),C.POINTER(SignalLayout)]
    dll.flux_signal_layout.restype = C.c_int
    dll.flux_scan_draw.argtypes = [C.POINTER(Caps),C.POINTER(Ops),C.POINTER(Dashboard)]
    dll.flux_scan_draw.restype = C.c_int
    dll.flux_refresh_init.argtypes = [C.POINTER(Refresh),C.POINTER(Caps),C.c_uint16]
    dll.flux_refresh_init.restype = C.c_int
    dll.flux_refresh_all.argtypes = [C.POINTER(Refresh)]
    dll.flux_refresh_all.restype = None
    dll.flux_refresh_step.argtypes = [C.POINTER(Refresh),C.c_uint32,C.c_uint32,C.c_uint16,RefreshClock,RefreshTile,C.c_void_p]
    dll.flux_refresh_step.restype = RefreshResult
    dll.flux_tile_stride.argtypes = [C.POINTER(Caps)]
    dll.flux_tile_stride.restype = C.c_uint32
    return dll


def rgb(value, fmt):
    if fmt == "mono1":
        return "#172018" if value else "#e7e6d6"
    if fmt == "gray4":
        v = value * 17
        return f"#{v:02x}{v:02x}{v:02x}"
    r,g,b = (value >> 11) & 31,(value >> 5) & 63,value & 31
    return f"#{r*255//31:02x}{g*255//63:02x}{b*255//31:02x}"


SCENES = {"mixed": 0, "adjacent": 1, "bursts": 2}


def receiver_config(settle=3000, dwell=3000, half=5000, scene="mixed", rows=48):
    if (any(type(v) is not int for v in (settle,dwell,half,rows)) or
            not 0 <= settle <= 20000 or not 100 <= dwell <= 20000 or
            not 500 <= half <= 25000 or not 1 <= rows <= 48 or scene not in SCENES):
        raise ValueError("invalid virtual receiver parameters")
    return {"settle_us":settle,"dwell_us":dwell,"half_width_hz":half,"scene":scene,
            "rows":rows,"bins":96,"sweep_us":96*dwell,
            "frame_us":max(500000,96*dwell),"history_bytes":96*rows,
            "under_settled":dwell<settle}


def synthetic_signal(frame, level, settle=3000, dwell=3000, half=5000, scene="mixed", rows=48):
    """Host-only C receiver sweeps, normalized for the display widgets."""
    receiver_config(settle,dwell,half,scene,rows)
    bins = 96
    dll = renderer()
    def row(t):
        buf = (C.c_uint8*bins)()
        if not dll.flux_virtual_preview_row(t,level,buf,bins,settle,dwell,half,SCENES[scene]):
            raise ValueError("virtual receiver rejected sweep")
        return list(buf)
    history = [row(frame+47-j) for j in range(rows)]
    return history[0], [v for r in history for v in r], bins, rows


RESOURCE_FEATURES = {"full":3,"sweep":1,"none":0}


def resource_plan(caps, total=65536, reserve=8192, tile_rows=8, rows=48, features="full"):
    if (any(type(v) is not int for v in (total,reserve,tile_rows,rows)) or
            not 0 <= reserve <= total <= 1048576 or not 1 <= tile_rows <= 64 or
            not 1 <= rows <= 48 or features not in RESOURCE_FEATURES):
        raise ValueError("invalid virtual resource budget")
    dll = renderer()
    plan = ResourcePlan()
    stride = dll.flux_tile_stride(C.byref(caps))
    if not dll.flux_resource_plan(total-reserve,stride,min(tile_rows,caps.height),96,rows,
                                  RESOURCE_FEATURES[features],C.byref(plan)):
        raise ValueError("resource planner refused configuration")
    result = {name:getattr(plan,name) for name,_ in plan._fields_}
    result.update(total_bytes=total,reserved_bytes=reserve,available_bytes=total-reserve,
                  requested_history_rows=rows,requested_tile_rows=tile_rows,features=features)
    return result


def render(*args, **kwargs):
    """Serialize theme selection and draw so simultaneous HTTP requests do not mix palettes."""
    with _THEME_RENDER_LOCK:
        return _render_unlocked(*args, **kwargs)


def _render_unlocked(profile_id, active="a", status="rx", frequency="146.520", secondary="443.500", dashboard=False, level=170, frame=0, scan=False, settle=3000, dwell=3000, half=5000, scene="mixed", rows=48, total=65536, reserve=8192, tile_rows=8, features="full", theme="flux-dark"):
    profiles = load_profiles()
    if profile_id not in profiles or active not in ("a","b") or status not in STATUS:
        raise ValueError("unknown profile, VFO or preview status")
    if theme not in RGB_THEMES:
        raise ValueError("unknown portable RGB565 color theme")
    if any(not re.fullmatch(r"[0-9]{1,4}\.[0-9]{3,5}", f) for f in (frequency,secondary)):
        raise ValueError("frequency must be in MHz with 3–5 decimals")
    if type(level) is not int or not 0 <= level <= 255 or type(frame) is not int or not 0 <= frame <= 1_000_000:
        raise ValueError("signal preview outside allowed range")
    rf_config = receiver_config(settle,dwell,half,scene,rows)
    p = profiles[profile_id]
    d = p["display"]
    caps = Caps(d["width"],d["height"],FORMATS[d["format"]],d["cell_w"],d["cell_h"])
    layout = Layout()
    dll = renderer()
    if not dll.flux_theme_select(RGB_THEMES[theme]):
        raise ValueError("portable color theme unavailable")
    if not dll.flux_display_layout(C.byref(caps),C.byref(layout)):
        raise ValueError("portable renderer refused this geometry")
    if features not in RESOURCE_FEATURES:
        raise ValueError("invalid virtual receiver capabilities")
    resources = resource_plan(caps,total,reserve,tile_rows,rows,features if dashboard or scan else "none")
    # With no room for even a line, report the failure instead of drawing a
    # misleading usable virtual screen. The SVG itself is a host diagnostic.
    requested_scan = scan
    scan = scan and bool(resources["sweep_ok"])
    visible = {}
    commands = []
    def fill(ctx, r, color):
        commands.append(("fill",(r.x,r.y,r.w,r.h),color))
    def text(ctx, r, s, fg, bg):
        commands.append(("text",(r.x,r.y,r.w,r.h),s.decode("ascii"),fg,bg,1))
    def scaled_text(ctx,r,s,fg,bg,scale):
        commands.append(("text",(r.x,r.y,r.w,r.h),s.decode("ascii"),fg,bg,scale))
    def present(ctx):
        commands.append(("present",))
        return 0
    ops = Ops(None,Fill(fill),Text(text),Present(present))
    header, role = STATUS[status]
    view = View(header.encode(),f"A {frequency}".encode(),f"B {secondary}".encode(),
                b"S5 | SIMULATED",b"MENU    SCAN",active=="b",role)
    sig = SignalLayout()
    dll.flux_signal_layout(C.byref(caps),C.byref(sig))
    if features == "none":
        view.detail = b"RF UNAVAILABLE"
        if status == "rx":
            view.header = b"NO RF"
    if not resources["display_ok"]:
        fill(None,Rect(0,0,caps.width,caps.height),0)
        text(None,Rect(0,0,caps.width,caps.cell_h),b"NO DISPLAY RAM",{1:1,2:15,3:65535}[caps.format],0)
        result = 0
    elif (dashboard or scan) and resources["sweep_ok"]:
        effective_rows = resources["history_rows"]
        trace, history, bins, _ = synthetic_signal(frame,level,settle,dwell,half,scene,max(1,effective_rows))
        tracebuf = (C.c_uint8*bins)(*trace)
        ringbuf = (C.c_uint8*len(history))(*history) if effective_rows else None
        spectrum = Spectrum(tracebuf,bins)
        waterfall = Waterfall(ringbuf,bins,effective_rows,bins,0,len(history)) if effective_rows else None
        dview = Dashboard(view,C.pointer(spectrum),C.pointer(waterfall) if effective_rows else None,max(trace),1)
        # A short label makes room for graphs; no suggestion of calibrated S units.
        dview.status.detail = b"SIMULATED RF"
        if scan:
            dview.status.header = b"SIM RF SCAN"
            dview.status.footer = (frequency if active=="a" else secondary).encode()
            result = dll.flux_scan_draw(C.byref(caps),C.byref(ops),C.byref(dview))
            visible = {"spectrum":True,"waterfall":bool(effective_rows)}
        else:
            result = dll.flux_dashboard_draw(C.byref(caps),C.byref(ops),ScaledText(scaled_text),C.byref(dview))
            visible = {"meter":bool(sig.meter.h),"spectrum":bool(sig.spectrum.h),
                       "waterfall":bool(sig.waterfall.h and effective_rows)}
    elif dashboard or requested_scan:
        view.detail = b"SCAN UNAVAILABLE"
        dview = Dashboard(view,None,None,0,0)
        result = dll.flux_dashboard_draw(C.byref(caps),C.byref(ops),ScaledText(scaled_text),C.byref(dview))
        visible = {"meter":False,"spectrum":False,"waterfall":False}
    else:
        result = dll.flux_display_status(C.byref(caps),C.byref(ops),C.byref(view))
    if result != 0:
        raise ValueError("portable renderer refused this geometry")
    # Each text rectangle gets a clip region; text remains legible at native geometry.
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{caps.width}" height="{caps.height}" viewBox="0 0 {caps.width} {caps.height}" role="img" aria-label="Portable Flux display preview">']
    for i, cmd in enumerate(commands):
        if cmd[0] == "present":
            continue
        x,y,w,h = cmd[1]
        bg = cmd[4] if cmd[0] == "text" else cmd[2]
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{rgb(bg,d["format"])}"/>')
        if cmd[0] == "text":
            s,fg = cmd[2:4]
            scale = cmd[5]
            cw,ch = caps.cell_w*scale,caps.cell_h*scale
            s = s[:w//cw]
            fs = min(ch - 1, cw*5//3)
            if not s or fs < 1:
                continue
            parts.append(f'<clipPath id="r{i}"><rect x="{x}" y="{y}" width="{w}" height="{h}"/></clipPath>')
            parts.append(f'<text x="{x}" y="{y+(h-ch)//2+ch-2*scale}" font-family="monospace" font-size="{fs}" textLength="{len(s)*cw}" lengthAdjust="spacingAndGlyphs" fill="{rgb(fg,d["format"])}" clip-path="url(#r{i})">{escape(s)}</text>')
    parts.append("</svg>")
    bits = BITS[d["format"]]
    return {"profile":p,"theme":theme if d["format"]=="rgb565" else "monochrome-unchanged",
            "receiver":rf_config,"resources":resources,"svg":"".join(parts),"frame_bytes":(caps.width*caps.height*bits+7)//8,
            "scanline_bytes":(caps.width*bits+7)//8, "commands":len(commands)-1,
            "layout":"expanded" if layout.kind == 1 else "compact",
            "dashboard":dashboard or scan or requested_scan, "view":"unavailable" if not resources["display_ok"] else "scan" if scan else "dashboard" if dashboard or requested_scan else "legacy",
            "widgets":visible}


def refresh_plan(profile_id, rows=8, budget_us=2000, spi_mhz=8):
    """Run the C scheduler against a modeled synchronous tile cost.

    100 us fixed per tile is an illustrative overhead, not a measured CPU
    rendering or controller timing. Bus payload assumes packed SPI bits.
    """
    profiles=load_profiles()
    if profile_id not in profiles or not 1<=rows<=64 or not 100<=budget_us<=20000 or not 1<=spi_mhz<=40:
        raise ValueError("invalid refresh plan parameters")
    d=profiles[profile_id]["display"]
    caps=Caps(d["width"],d["height"],FORMATS[d["format"]],d["cell_w"],d["cell_h"])
    dll=renderer()
    state=Refresh()
    if not dll.flux_refresh_init(C.byref(state),C.byref(caps),rows):
        raise ValueError("unsupported tile geometry")
    stride=dll.flux_tile_stride(C.byref(caps))
    def cost(n):
        return 100+(stride*n*8+spi_mhz-1)//spi_mhz
    worst=cost(rows)
    time=0
    schedule=[]
    def now(ctx):
        return time
    def tile(ctx,region):
        nonlocal time
        time+=cost(region.h)
        return 0
    clock,transfer=RefreshClock(now),RefreshTile(tile)
    dll.flux_refresh_all(C.byref(state))
    while state.pending:
        r=dll.flux_refresh_step(C.byref(state),budget_us,worst,256,clock,transfer,None)
        if not r.tiles:
            break
        schedule.append({"tiles":r.tiles,"elapsed_us":r.elapsed_us,"remaining":state.pending})
    return {"model_only":True,"tile_bytes":stride*rows,"full_frame_bytes":stride*caps.height,
            "worst_us":worst,"budget_us":budget_us,"bands":state.bands,
            "remaining":state.pending,"cycles":len(schedule),"total_transfer_us":time,
            "schedule":schedule}

def schedule_lab(profile_id, cpu=48, spi=8, dwell=3000, rows=4, audio=1, split=1):
    """One second of modeled scheduling, not hardware measurements."""
    profiles = load_profiles()
    if (profile_id not in profiles or any(type(x) is not int for x in (cpu,spi,dwell,rows,audio,split))
            or not 8 <= cpu <= 240 or not 1 <= spi <= 40 or not 100 <= dwell <= 20000
            or not 1 <= rows <= 64 or audio not in (0,1) or split not in (0,1)):
        raise ValueError("invalid scheduling parameters")
    d = profiles[profile_id]["display"]
    caps = Caps(d["width"],d["height"],FORMATS[d["format"]],d["cell_w"],d["cell_h"])
    result = ScheduleResult()
    if not renderer().flux_schedule_lab(C.byref(caps),cpu,spi,dwell,rows,audio,split,C.byref(result)):
        raise ValueError("unsupported scheduling geometry")
    values = {name:getattr(result,name) for name,_ in result._fields_}
    values.update(model_only=True,cpu_mhz=cpu,spi_mhz=spi,dwell_us=dwell,tile_rows=rows,
                  audio_enabled=bool(audio),split_settle=bool(split))
    return values

def session_lab(fault=0):
    """Run a deterministic virtual ownership handoff; no physical hardware."""
    if type(fault) is not int or fault not in (0,1):
        raise ValueError("invalid restore fault setting")
    events = (SessionEvent*16)()
    n = renderer().flux_session_lab(fault,events,len(events))
    if not 0 < n <= len(events):
        raise ValueError("session scenario failed")
    names = {0:"Idle",2:"Scan started",3:"Scan tuned",4:"Sample acquired",
             5:"Receiver restored",6:"Foreground granted",100:"Operator requests RF and audio",
             101:"Operator changes frequency",102:"Foreground released",
             4294967295:"Restore failed; ownership retained"}
    return {"model_only":True,"events":[
        {"event":names[e.event],"hz":e.hz,"epoch":e.epoch,
         "held":[name for i,name in enumerate(("RF","Audio","Display","Bus")) if e.held_mask & (1<<i)]}
        for e in events[:n]]}
