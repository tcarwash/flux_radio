#!/usr/bin/env python3
"""Run the pinned UV-21 Cortex-M4 image with Flux catalog diagnostics.

This process imports the upstream board model from a validated checkout. Its
radio, signals and SPI memory are virtual. No serial port or radio is opened.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def serve(source, image, host, port):
    tools = Path(__file__).resolve().parent
    sys.path.insert(0, str(tools))
    import flux_uv21_catalog as catalog
    import flux_uv21_reference as ref
    source = ref.validate_source(source, require_sotto=False)
    image = Path(image).resolve()
    if not image.is_file() or not image.with_suffix(".elf").is_file():
        raise ValueError("the UV-21 emulator requires the matched .bin and .elf")
    if not (1 <= port <= 65535):
        raise ValueError("invalid HTTP port")
    # Force the actual upstream models, not the unrelated Flux K6 simulator.
    sys.path.insert(0, str(source))
    from sim.uv21 import board, workbench
    from sim import workbench as shared
    from modem import picmod, uv21mod
    nm = subprocess.check_output(["llvm-nm",str(image.with_suffix(".elf"))],text=True)
    syms = {fields[2]:int(fields[0],16) for ln in nm.splitlines()
            if len(fields := ln.split()) == 3 and re.fullmatch(r"[0-9a-fA-F]+",fields[0])}
    data = image.read_bytes()
    if not {"flux_display_status","flux_uv21_status"} <= syms.keys():
        raise ValueError("not a linked Flux UV-21 image")
    if len(data) > 61440 or len(data) < 1024:
        raise ValueError("UV-21 emulator image size outside app range")

    def linked(key=board.KEY):
        return (picmod.key_image(data,key) if key is not None else data), syms
    board.build = linked

    modules = {}
    for m in catalog.entries():
        modules[m["id"]] = (m, catalog.compile_code(source,m))

    class FluxWorkbench(workbench.Workbench):
        def __init__(self):
            # Board execution can hold self.lock for many seconds while a
            # Cortex-M4 module runs. Keep job status independent so polling
            # never blocks on virtual CPU execution.
            self.job_lock = threading.Lock()
            self.jobs = {"status":"idle"}
            self.sequence = 0
            super().__init__()

        def submit(self, module_id):
            if module_id not in modules:
                raise ValueError("no matching UV-21 module")
            with self.job_lock:
                if self.jobs["status"] in ("queued","running"):
                    raise ValueError("module already running")
                self.sequence += 1
                job = {"id":self.sequence,"module":module_id,"status":"queued"}
                self.jobs = job
            threading.Thread(target=self.execute, args=(job,),daemon=True).start()
            return job.copy()

        def execute(self, job):
            with self.job_lock:
                job["status"] = "running"
            with self.lock:
                board_obj = self.board
                try:
                    m,(code,entry) = modules[job["module"]]
                    img = uv21mod.image(code,entry,job["id"],board.KEY)
                    result = ""
                    for i,line in enumerate(uv21mod.lines(img)):
                        board_obj.serial_in((line+"\n").encode())
                        output = ""
                        timeout = 140 if i == len(uv21mod.lines(img))-1 else 6
                        end = board_obj.seconds + timeout
                        pattern = r"um end ([0-9a-f]{8})" if i == len(uv21mod.lines(img))-1 else r"um (ok|bad)[^\r\n]*"
                        match = None
                        while board_obj.seconds < end and len(output) < 25000:
                            output += board_obj.step(350000)
                            match = re.search(pattern,output)
                            if match:
                                break
                        result += output
                        if not match:
                            raise RuntimeError("module loader timeout at line " + str(i))
                        if i < len(uv21mod.lines(img))-1 and not match.group().startswith("um ok"):
                            raise RuntimeError("module refused line: " + match.group()[:80])
                    if any(r==0x36 and v!=0x22 for r,v in board_obj.tx_watch):
                        raise RuntimeError("unexpected PA control while running module")
                    self.serial = (self.serial + result)[-8000:]
                    with self.job_lock:
                        job.update(status="done",return_hex=match.group(1),
                                   output=result[-5000:])
                except Exception as exc:
                    with self.job_lock:
                        job.update(status="error",error=str(exc))

    wb = FluxWorkbench()
    page = Path(source)/"sim/uv21/templates/index.html"
    fragment = (tools.parent/"sim/uv21_flux_catalog.html").read_text()
    html = page.read_text().replace("</body>",fragment+"\n</body>")
    with tempfile.TemporaryDirectory(prefix="flux-uv21-emu-") as tmp:
        rendered = Path(tmp)/"index.html"
        rendered.write_text(html)
        BaseHandler = workbench.handler(wb,str(rendered))

        class Handler(BaseHandler):
            def do_GET(self):
                route = self.path.split("?")[0]
                if route == "/api/flux/catalog":
                    return self.send({"target":"uv21","abi":"U2M","emulated":True,
                                      "real_radio":False,"modules":catalog.entries()})
                if route == "/api/flux/job":
                    with wb.job_lock:
                        snapshot = wb.jobs.copy()
                    return self.send(snapshot)
                if route == "/api/flux/build":
                    return self.send({"target":"uv21","upstream":ref.REV,
                                      "image_sha256":__import__("hashlib").sha256(data).hexdigest(),
                                      "image_bytes":len(data), "flash_free_bytes":61440-len(data),
                                      "flashed":False})
                return super().do_GET()

            def do_POST(self):
                route = self.path.split("?")[0]
                if route != "/api/flux/run-module":
                    return super().do_POST()
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if n < 2 or n > 256:
                        raise ValueError("invalid request size")
                    req = json.loads(self.rfile.read(n))
                    if set(req) != {"id"} or not isinstance(req["id"],str):
                        raise ValueError("expected catalog module id")
                    return self.send(wb.submit(req["id"]))
                except Exception as exc:
                    return self.send({"error":str(exc)},code=400)

        server = shared.ThreadingHTTPServer((host,port),Handler)
        print(f"Flux UV-21 real-image emulator on http://{host}:{port}/",flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            wb.running = False
            server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--image",required=True,type=Path)
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=5057)
    a=parser.parse_args()
    serve(a.source,a.image,a.host,a.port)


if __name__=="__main__":
    main()
