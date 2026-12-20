"""Real-browser smoke gate for responsive Designer (optional Playwright).

Uses the system Chromium in headless mode, local Flask server, synthetic
radio state and NO serial/RF/firmware writes. Runs when Playwright is installed.
SPDX-License-Identifier: MIT
"""
import json
import os
import sys
import threading
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))

def test_designer_target_switch_palette_and_source_export(tmp_path):
    sync=pytest.importorskip("playwright.sync_api")
    from werkzeug.serving import make_server
    from k6_store import create_app
    app=create_app()
    server=make_server("127.0.0.1",0,app)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    errors=[]
    try:
        with sync.sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,
                executable_path=os.environ.get(
                    "CHROMIUM_BIN", "/opt/google/chrome/chrome"),
                args=["--no-sandbox","--disable-dev-shm-usage"])
            try:
                page=browser.new_page(viewport={"width":1440,"height":1100},
                                      accept_downloads=True)
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}/themes",
                          wait_until="networkidle",timeout=30000)
                page.locator("[data-target-preview-screen]").wait_for()
                assert page.locator("[data-target-preview-screen]").get_attribute(
                    "viewBox")=="0 0 128 160"
                assert "UV-21" in page.locator("[data-target-preview-heading]").inner_text()
                assert page.locator(
                    '[data-target-preview-screen] [data-widget="vfo-a-frequency"]'
                ).count()==1
                assert "no uv-21 theme installer" in page.locator(
                    "[data-target-preview-status]").inner_text().lower()
                assert page.locator("[data-editor-screen]").get_attribute(
                    "viewBox")=="0 0 128 64" # same K6 native editor
                original=page.locator("[data-editor-custom]").input_value()

                # SURF remains horizontal and the selected device remains
                # physically portrait; palette alters preview, not K6T code.
                page.locator("[data-target-preview-view]").select_option("surf")
                assert page.locator("[data-target-preview-screen]").get_attribute(
                    "viewBox")=="0 0 128 160"
                assert page.locator(
                    '[data-target-preview-screen] rect[x="79"]').count()>0
                page.locator('[data-theme-color-role="background"]').fill("#202b37")
                assert original==page.locator("[data-editor-custom]").input_value()
                assert page.locator(
                    '[data-target-preview-screen] rect[fill="#202b37"]').count()>0
                page.locator("[data-target-preview-view]").select_option("vfo")
                page.screenshot(path=str(tmp_path/"uv21-designer.png"),full_page=True)

                # Both K6 targets use native mono geometry, one K6T source.
                for target in ("k6-fd6818b","k6-fd6818"):
                    page.locator("[data-target-preview-select]").select_option(target)
                    assert page.locator("[data-target-preview-screen]").get_attribute(
                        "viewBox")=="0 0 128 64"
                    assert "Native mono" in page.locator(
                        "[data-target-preview-badge]").inner_text()

                # Station dashboard widgets are deliberately synthetic,
                # responsive on all three targets and not serialized as K6T.
                page.locator("[data-target-preview-view]").select_option("station")
                for target,height in (("k6-fd6818b",64),("k6-fd6818",64),("uv21",160)):
                    page.locator("[data-target-preview-select]").select_option(target)
                    screen=page.locator("[data-target-preview-screen]")
                    assert screen.get_attribute("viewBox")==f"0 0 128 {height}"
                    page.locator("[data-target-preview-station]").select_option("heard")
                    assert "HEARD AG7SU" in screen.text_content()
                    assert "SMART SCAN" in screen.text_content()
                    assert "INBOX" in screen.text_content()
                    page.locator("[data-target-preview-station]").select_option("empty")
                    assert "HEARD --" in screen.text_content()
                    assert "AG7SU" not in screen.text_content()
                assert original==page.locator("[data-editor-custom]").input_value()
                page.locator("[data-target-preview-view]").select_option("vfo")

                # Reorder shared bindings and export the exact FDB1 wire object.
                page.locator("[data-target-preview-view]").select_option("dashboard")
                page.locator("[data-target-preview-select]").select_option("k6-fd6818")
                page.locator("[data-target-preview-station]").select_option("heard")
                order=page.locator("[data-dashboard-order]")
                order.select_option("5")
                page.locator("[data-dashboard-up]").click()
                assert page.locator("[data-target-preview-screen]").get_by_text("RX 146.520",exact=True).count()==1
                page.locator("[data-dashboard-remove]").click()
                page.locator("[data-dashboard-available]").select_option("5")
                page.locator("[data-dashboard-add]").click()
                with page.expect_download() as asset:
                    page.locator("[data-dashboard-export]").click()
                raw=Path(asset.value.path()).read_bytes()
                import zlib
                assert raw[:6]==b"FDB1\x05\x00"
                assert list(raw[6:12])==[1,3,4,2,5,0]
                assert int.from_bytes(raw[12:],"little")==zlib.crc32(raw[:12])
                assert original==page.locator("[data-editor-custom]").input_value()
                order.select_option("3")
                page.locator("[data-dashboard-remove]").click()
                page.locator("[data-dashboard-available]").select_option("6")
                page.locator("[data-dashboard-add]").click()
                page.locator("[data-dashboard-available]").select_option("7")
                page.locator("[data-dashboard-add]").click()
                assert page.locator("[data-dashboard-add]").is_disabled()
                page.locator("[data-target-preview-select]").select_option("uv21")
                assert page.locator("[data-target-preview-screen]").get_by_text("RSSI -87 dBm",exact=True).count()==1
                assert page.locator("[data-target-preview-screen]").get_by_text("BAT 3/4",exact=True).count()==1
                with page.expect_download() as asset:
                    page.locator("[data-dashboard-export]").click()
                raw=Path(asset.value.path()).read_bytes()
                assert raw[:6]==b"FDB1\x06\x00" and list(raw[6:12])==[1,4,2,5,6,7]
                assert int.from_bytes(raw[12:],"little")==zlib.crc32(raw[:12])
                page.locator("[data-target-preview-view]").select_option("vfo")

                # Export/source import is separate from K6T and guards
                # safety flags. Full UX through browser and Flask handler.
                page.locator("[data-target-preview-select]").select_option("uv21")
                page.locator("[data-editor-name]").fill("Shared Designer")
                with page.expect_download() as downloaded:
                    page.locator("[data-editor-design-export]").click()
                content=json.loads(Path(downloaded.value.path()).read_text())
                page.locator("[data-editor-uv21-command]").click()
                page.wait_for_function("""() => document.querySelector(
                    '[data-editor-uv21-command-value]').value.startsWith('th set ')""",
                    timeout=6000)
                wire=page.locator("[data-editor-uv21-command-value]").input_value()
                from flux_theme_uart import command_from_palette
                from flux_theme_design import DEFAULT_PALETTE
                assert wire==command_from_palette({
                    **DEFAULT_PALETTE,"background":"#202b37"})
                assert content["name"]=="Shared Designer"
                assert content["palette"]["background"]=="#202b37"
                assert content["native_installable"] is False
                assert content["source"]["k6_theme"]==original
                page.locator('[data-theme-color-role="background"]').fill("#101d25")
                page.locator("[data-editor-design-file]").set_input_files({
                    "name":"shared.fluxdesign.json","mimeType":"application/json",
                    "buffer":json.dumps(content).encode("utf-8")})
                page.wait_for_function("""() => document.querySelector('[data-theme-color-role="background"]').value === '#202b37'""", timeout=6000)
                assert page.locator('[data-theme-color-role="background"]').input_value()=="#202b37"
                assert page.locator("[data-editor-custom]").input_value()==original
                assert not errors,errors
                assert (tmp_path/"uv21-designer.png").stat().st_size>2500
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
