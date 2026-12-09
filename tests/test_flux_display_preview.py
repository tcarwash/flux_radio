"""Exercise the actual portable C renderer and isolate it from radio operations."""
from copy import deepcopy
import json
from xml.etree import ElementTree as ET
import pytest
from sim.flux_display_preview import load_profiles, render, rgb

NS = {"s": "http://www.w3.org/2000/svg"}

@pytest.mark.parametrize("profile,geometry,layout,bytes_,line", [
    ("k6-fd6818b",(128,64),"compact",1024,16),
    ("k6-fd6818",(128,64),"compact",1024,16),
    ("virtual-color-portrait",(128,160),"expanded",40960,256),
    ("uv21-at32f421-reference",(128,160),"expanded",40960,256),
    ("uv21",(128,160),"expanded",40960,256),
    ("virtual-color-landscape",(240,135),"expanded",64800,480),
    ("virtual-gray",(96,64),"compact",3072,48),
    ("virtual-mono-small",(72,50),"compact",450,9),
])
def test_real_renderer(profile,geometry,layout,bytes_,line):
    r = render(profile)
    root = ET.fromstring(r["svg"])
    w,h = geometry
    assert root.attrib["viewBox"] == f"0 0 {w} {h}"
    assert r["layout"] == layout
    assert (r["frame_bytes"],r["scanline_bytes"]) == (bytes_,line)
    for rect in root.findall(".//s:rect",NS):
        x,y,rw,rh = (int(rect.attrib[k]) for k in ("x","y","width","height"))
        assert 0 <= x < w and 0 <= y < h and x+rw <= w and y+rh <= h
    text = [node.text for node in root.findall("s:text",NS)]
    assert "RX FM" in text and "A 146.520" in text and "B 443.500" in text
    assert any(s.startswith("S5") for s in text) == (profile != "virtual-mono-small")

def test_selection_and_color():
    def fill(profile,active,status):
        root=ET.fromstring(render(profile,active,status)["svg"])
        return [r.attrib["fill"] for r in root.findall("s:rect",NS)]
    assert fill("k6-fd6818b","a","rx") != fill("k6-fd6818b","b","rx")
    assert fill("virtual-color-portrait","a","rx") != fill("virtual-color-portrait","b","rx")
    def header_color(status):
        root=ET.fromstring(render("virtual-color-portrait",status=status)["svg"])
        return root.find("s:text",NS).attrib["fill"]
    assert len({header_color("rx"),header_color("tx-preview"),header_color("warning")}) == 3
    assert rgb(0xf800,"rgb565") == "#ff0000"

@pytest.mark.parametrize("kwargs",[
    {"profile_id":"uv21-unverified"},
    {"active":"c"},
    {"status":"tx"},
    {"frequency":"<svg>"},
    {"secondary":"1.0"},
])
def test_invalid_preview(kwargs):
    with pytest.raises(ValueError):
        render(**({"profile_id":"k6-fd6818b"} | kwargs))

def test_synthetic_profile_cannot_claim_hardware(tmp_path):
    profiles=list(load_profiles().values())
    p=deepcopy(next(profile for profile in profiles if profile["id"]=="virtual-color-portrait"))
    p["services"]["rf"]="available"
    path=tmp_path/"profiles.json"
    path.write_text(json.dumps({"schema":1,"devices":[p]}))
    with pytest.raises(ValueError,match="display-only"):
        load_profiles(path)
    p=deepcopy(next(profile for profile in profiles if profile["id"]=="virtual-color-portrait"))
    p["execution"]="k6-emulator"
    path.write_text(json.dumps({"schema":1,"devices":[p]}))
    with pytest.raises(ValueError,match="display-only"):
        load_profiles(path)

def test_workbench_routes_are_independent():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    # No methods: any attempt to access the running K6 would fail.
    client=create_app(object()).test_client()
    page=client.get("/display-lab")
    assert page.status_code==200 and b"Virtual color" in page.data
    response=client.get("/api/device-profiles")
    assert len(response.json["devices"])==8
    assert any(x["id"]=="k6-fd6818" for x in response.json["devices"])
    response=client.get("/api/display-preview?profile=virtual-color-portrait&active=b&status=warning")
    assert response.status_code==200 and "WARNING" in response.json["svg"]
    assert client.get("/api/display-preview?profile=unknown").status_code==400

@pytest.mark.parametrize("profile",list(load_profiles()))
def test_dashboard_and_scan(profile):
    basic = ET.fromstring(render(profile)["svg"])
    result = render(profile,dashboard=True)
    dashboard = ET.fromstring(result["svg"])
    assert result["view"] == "dashboard"
    # Font grows only if the complete label fits, not by truncating frequency.
    b = basic.findall("s:text",NS)[1]
    d = dashboard.findall("s:text",NS)[1]
    assert b.text == d.text == "A 146.520"
    assert int(d.attrib["font-size"]) >= int(b.attrib["font-size"])
    if profile.startswith("virtual-color") or profile in ("uv21-at32f421-reference","uv21"):
        assert result["widgets"] == {"meter":True,"spectrum":True,"waterfall":True}
        assert int(d.attrib["font-size"]) > int(b.attrib["font-size"])
        assert render(profile,dashboard=True,frame=5)["svg"] != result["svg"]
    elif profile=="virtual-mono-small":
        assert not any(result["widgets"].values())
    else:
        assert result["widgets"] == {"meter":True,"spectrum":False,"waterfall":False}
    scan = render(profile,scan=True,active="b")
    assert scan["view"] == "scan" and scan["widgets"] == {"spectrum":True,"waterfall":True}
    root = ET.fromstring(scan["svg"])
    assert [node.text for node in root.findall("s:text",NS)] == ["SIM RF SCAN","443.500"]
    width,height = (scan["profile"]["display"][k] for k in ("width","height"))
    for rect in root.findall(".//s:rect",NS):
        x,y,w,h = (int(rect.attrib[k]) for k in ("x","y","width","height"))
        assert 0 <= x < width and 0 <= y < height and x+w <= width and y+h <= height

def test_preview_rejects_invalid_signal_and_view():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client=create_app(object()).test_client()
    for query in ("view=unknown","level=-1","level=256","level=foo","frame=-1","frame=1000001"):
        assert client.get("/api/display-preview?"+query).status_code==400
    for view in ("dashboard","scan"):
        r=client.get("/api/display-preview?view="+view)
        assert r.status_code==200 and r.json["view"]==view


def test_refresh_plan_runs_native_scheduler():
    from sim.flux_display_preview import refresh_plan
    mono=refresh_plan("k6-fd6818b",rows=8)
    assert mono["tile_bytes"]==128 and mono["full_frame_bytes"]==1024
    assert mono["cycles"]==1 and mono["remaining"]==0
    color=refresh_plan("virtual-color-portrait",rows=4)
    assert color["model_only"] and color["tile_bytes"]==1024
    assert color["cycles"]==40 and color["remaining"]==0
    assert all(s["elapsed_us"]<=2000 for s in color["schedule"])
    assert sum(s["tiles"] for s in color["schedule"])==color["bands"]
    blocked=refresh_plan("virtual-color-portrait",rows=8)
    assert blocked["cycles"]==0 and blocked["remaining"]==20
    odd=refresh_plan("virtual-color-landscape",rows=2)
    assert odd["total_transfer_us"]==64800+68*100
    with pytest.raises(ValueError):
        refresh_plan("virtual-color-portrait",rows=0)


def test_refresh_plan_route_is_independent():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client=create_app(object()).test_client()
    r=client.get("/api/display-refresh-plan?profile=virtual-color-portrait&rows=4")
    assert r.status_code==200 and r.json["cycles"]==40
    for query in ("rows=0","spi_mhz=0","budget_us=bad","profile=unknown"):
        assert client.get("/api/display-refresh-plan?"+query).status_code==400


def test_virtual_receiver_history_is_continuous():
    from sim.flux_display_preview import synthetic_signal
    row, hist, bins, rows = synthetic_signal(0, 255)
    nxt, nxt_hist, _, _ = synthetic_signal(1, 255)
    assert bins == 96 and rows == 48 and len(hist) == bins*rows
    assert row == hist[:bins] and nxt == nxt_hist[:bins]
    assert nxt_hist[bins:] == hist[:-bins]
    assert min(row) == 0 and max(row) == 255
    assert all(v == 0 for v in synthetic_signal(0, 0)[1])
    assert synthetic_signal(0, 255) == (row, hist, bins, rows)


def test_configurable_virtual_receiver():
    from sim.flux_display_preview import synthetic_signal, receiver_config
    full, history, _, _ = synthetic_signal(0,255,scene="adjacent",half=500)
    fast, _, _, _ = synthetic_signal(0,255,scene="adjacent",half=500,dwell=1500)
    assert max(full) == 255 and max(fast) == 127
    wide, _, _, _ = synthetic_signal(0,255,scene="adjacent",half=15000)
    assert sum(v>0 for v in wide) > sum(v>0 for v in full)
    row, short, bins, rows = synthetic_signal(0,255,scene="adjacent",half=500,rows=8)
    assert row == full and short == history[:8*96] and (bins,rows)==(96,8)
    timing = receiver_config(dwell=20000,rows=8)
    assert timing["sweep_us"] == timing["frame_us"] == 1920000
    assert timing["history_bytes"] == 768
    bursts = [max(synthetic_signal(f,255,scene="bursts")[0]) for f in range(8)]
    assert min(bursts)==0 and max(bursts)>0
    for opts in ({"settle":-1},{"dwell":0},{"half":25001},{"scene":"unknown"},{"rows":0}):
        with pytest.raises(ValueError):
            receiver_config(**opts)


def test_virtual_receiver_controls_route():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client=create_app(object()).test_client()
    r=client.get("/api/display-preview?view=scan&scene=adjacent&settle=6000&dwell=1000&history=8&half=500")
    assert r.status_code == 200
    assert r.json["receiver"]["under_settled"]
    assert r.json["receiver"]["sweep_us"] == 96000
    assert r.json["receiver"]["history_bytes"] == 768
    for query in ("settle=bad","dwell=0","half=0","scene=nope","history=49"):
        assert client.get("/api/display-preview?"+query).status_code==400


def test_budget_adapts_actual_rendering():
    profile = "virtual-color-portrait"
    large = render(profile,scan=True)
    small = render(profile,scan=True,total=1024,reserve=512)
    assert large["resources"]["history_rows"] == 48
    assert small["resources"]["history_rows"] == 1
    assert small["resources"]["tile_rows"] == 1
    assert small["widgets"] == {"spectrum":True,"waterfall":True}
    trace = render(profile,scan=True,total=352,reserve=0)
    assert trace["widgets"] == {"spectrum":True,"waterfall":False}
    assert trace["view"] == "scan"
    assert trace["resources"]["free_bytes"] == 0
    fallback = render(profile,scan=True,total=351,reserve=0)
    assert fallback["view"] == "dashboard"
    assert not any(fallback["widgets"].values())
    assert "SCAN UNAVAILABLE" in fallback["svg"]
    unavailable = render(profile,scan=True,total=255,reserve=0)
    assert unavailable["view"] == "unavailable"
    assert not unavailable["resources"]["display_ok"]
    no_rf = render(profile,scan=True,features="none")
    assert not any(no_rf["widgets"].values())
    assert "NO RF" in no_rf["svg"]
    assert no_rf["resources"]["trace_bytes"] == 0
    assert not render(profile,scan=True,features="sweep")["widgets"]["waterfall"]
    assert large["svg"] != trace["svg"]
    for result in (large,small,trace,fallback,unavailable,no_rf):
        mem = result["resources"]
        assert sum(mem[k] for k in ("tile_bytes","trace_bytes","history_bytes","free_bytes")) == mem["available_bytes"]


def test_budget_api():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client=create_app(object()).test_client()
    r=client.get("/api/display-preview?profile=virtual-color-portrait&view=scan&ram=1024&reserve=512")
    assert r.status_code==200 and r.json["resources"]["history_rows"]==1
    for query in ("ram=-1","ram=1024&reserve=2048","tile_rows=0","features=bogus","ram=1048577"):
        assert client.get("/api/display-preview?"+query).status_code==400


def test_schedule_lab_protects_deadlines_and_reports_starvation():
    from sim.flux_display_preview import schedule_lab
    p = "virtual-color-portrait"
    blocking = schedule_lab(p,rows=4,split=0)
    split = schedule_lab(p,rows=4,split=1)
    for result in (blocking,split):
        assert result["model_only"] and result["elapsed_us"] == 1000000
        assert result["audio_jobs"] == 500 and result["audio_misses"] == 0
        assert result["input_jobs"] == 100 and result["input_misses"] == 0
        assert result["lcd_tiles"] == 400 and result["overruns"] == 0
    assert blocking["rf_bins"] == 0 and split["rf_bins"] > 200
    assert split["rf_sweeps"] == split["rf_bins"]//96
    large = schedule_lab(p,rows=8)
    assert large["lcd_tiles"] == 0 and large["pending_tiles"] == 20
    assert large["rf_bins"] > 0
    slow = schedule_lab(p,cpu=16,rows=4)
    assert slow["lcd_tiles"] == 0 and slow["pending_tiles"] == 40
    assert schedule_lab(p,cpu=16,rows=2)["lcd_tiles"] > 0
    no_audio = schedule_lab(p,rows=4,audio=0,split=0)
    assert no_audio["audio_jobs"] == 0 and no_audio["rf_bins"] > 0
    for result in (blocking,split,large,slow,no_audio):
        assert 0 <= result["idle_us"] <= result["elapsed_us"]


def test_schedule_lab_route():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client = create_app(object()).test_client()
    r = client.get("/api/schedule-lab?profile=virtual-color-portrait&rows=4")
    assert r.status_code == 200 and r.json["rf_bins"] > 200
    for q in ("cpu=7","spi=0","dwell=0","rows=0","audio=2","split=bogus","profile=unknown"):
        assert client.get("/api/schedule-lab?"+q).status_code == 400


def test_session_lab_handoff_and_fault():
    from sim.flux_display_preview import session_lab
    normal = session_lab()["events"]
    assert normal[3]["event"] == "Receiver restored"
    assert normal[4]["held"] == ["RF","Audio"]
    assert normal[-1] == {"event":"Idle","hz":443500000,"epoch":2,"held":[]}
    fault = session_lab(1)["events"]
    assert fault[3]["event"] == "Restore failed; ownership retained"
    assert fault[3]["held"] == ["RF"]
    assert fault[:3] + fault[4:] == normal
    with pytest.raises(ValueError):
        session_lab(2)


def test_session_lab_route_is_independent():
    pytest.importorskip("flask")
    pytest.importorskip("unicorn")
    from sim.k6ide import create_app
    client = create_app(object()).test_client()
    result = client.get("/api/session-lab?fault=1")
    assert result.status_code == 200 and result.json["model_only"]
    assert result.json["events"][-1]["held"] == []
    for q in ("fault=2","fault=bad"):
        assert client.get("/api/session-lab?"+q).status_code == 400

def test_portable_rgb565_color_themes_affect_ui_and_waterfall():
    palettes = {}
    for name in ("flux-dark","amber","arctic","contrast"):
        obj = render("uv21", dashboard=True, theme=name, frame=4)
        assert obj["theme"] == name
        palettes[name] = obj["svg"]
    assert len(set(palettes.values())) == 4
    mono1 = render("k6-fd6818b", theme="flux-dark")
    mono2 = render("k6-fd6818b", theme="contrast")
    assert mono1["svg"] == mono2["svg"]
    assert mono2["theme"] == "monochrome-unchanged"
    with pytest.raises(ValueError,match="theme"):
        render("uv21",theme="../../../../invalid")

def test_threaded_preview_requests_never_mix_rgb_palettes():
    from concurrent.futures import ThreadPoolExecutor
    themes=("flux-dark","amber","arctic","contrast")
    expected={name:render("uv21",theme=name,dashboard=True,frame=3)["svg"]
              for name in themes}
    with ThreadPoolExecutor(max_workers=8) as pool:
        actual=list(pool.map(lambda name:render("uv21",theme=name,dashboard=True,frame=3)["svg"],
                             themes*8))
    assert actual==[expected[name] for name in themes*8]
