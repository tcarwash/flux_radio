"""Bounded live serial adapter. No reboot, flash, persistent store or TX.

UV21 native loader protocol; K6 retains its established live backend.
Only explicitly admitted locally built catalog products may be signed.
"""
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import time
import zlib
from contextlib import contextmanager

from k6_port_lock import serial_lock

UV21 = "uv21-v006"
# First admission: non-retuning, finite, read-only diagnostic. Other catalog
# products need individual runtime qualification before exposing live run.
LIVE_IDS = frozenset(("shared:rx_status",))
MAX_OUTPUT = 16384
MAX_LINE = 512

class LiveError(RuntimeError):
    pass

class LiveTimeout(LiveError):
    pass

class UV21Link:
    def __init__(self, port, timeout=3.0):
        self.port = port
        self.timeout = timeout
        self.buf = b""

    def send(self, line):
        self.port.write((line+"\n").encode("ascii"))
        self.port.flush()

    def read_line(self, deadline):
        while time.monotonic() < deadline:
            if b"\n" in self.buf:
                line,self.buf=self.buf.split(b"\n",1)
                if len(line)>MAX_LINE:
                    raise LiveError("Overlong serial response")
                return line.decode("ascii","replace").strip()
            self.buf += self.port.read(min(256, self.port.in_waiting or 1))
            if len(self.buf)>MAX_OUTPUT:
                raise LiveError("Serial response exceeds limit")
        raise LiveTimeout("Live serial response timed out; no reset requested")

    def exchange(self, command, pattern, prefix):
        self.send(command)
        deadline=time.monotonic()+self.timeout
        while True:
            line=self.read_line(deadline)
            m=re.fullmatch(pattern,line)
            if m:return m
            if line.startswith(prefix+" bad") or line.startswith(prefix+" ok") or line==prefix+" idle":
                raise LiveError("Unexpected or rejected "+prefix+" response: "+line[:120])

    def status(self):
        # Require both independent protocol responses. No loader commands.
        # Only the idempotent identity queries may be retried. Never
        # replay a state-changing command after an ambiguous reply.
        def query(command,pattern,prefix):
            try:
                return self.exchange(command,pattern,prefix)
            except LiveTimeout:
                self.buf=b""
                self.send("")
                time.sleep(.2)
                return self.exchange(command,pattern,prefix)
        a=query("um ?",r"um abi=2 room=([0-9a-f]{4}) stk=([0-9a-f]{4})","um")
        f=query("fs ?",r"fs status build=(flux-[0-9a-f]+) base=160000 end=1e0000 readonly=1 stk=([0-9a-f]{4})","fs")
        room=int(a[1],16)
        if room!=12288:
            raise LiveError("Unexpected UV21 execution arena")
        return dict(target=UV21,build=f[1],loader_abi=2,arena_bytes=room,
                    stack_spare_bytes=min(int(a[2],16),int(f[2],16)),
                    nor_read_only=True,capabilities=["status","ram_run","palette"])

    def ui_caps(self):
        m=self.exchange("ui ?",r"ui caps foreground=([01]) keys=1 snap=([12])","ui")
        return dict(foreground=m[1]=="1",virtual_keys=True,
                    screenshot=m[1]=="1" or m[2]=="2",width=128,height=160,encoding="rgb565-be")

    def virtual_key(self,key,*,long=False):
        names=tuple(str(i) for i in range(10))+("STAR","POUND","MENU","EXIT","UP","DOWN","VM","AB")
        if key not in names or (long and key!="0"):
            raise LiveError("Unsupported UV21 key gesture")
        caps=self.ui_caps()
        if long and caps["foreground"]:
            raise LiveError("Long 0 is only supported in native SURF")
        self.exchange(f"ui key {names.index(key):02x}"+("l" if long else ""),
                      r"ui ok key","ui")
        return dict(key=key,long=long,accepted=True)

    def screenshot(self):
        """Exact foreground repaint as RGB565 bytes, not a GRAM read.
        Validate complete windows, coverage, bounds and end CRC before use.
        """
        if not self.ui_caps()["screenshot"]:
            raise LiveError("Screenshot unavailable")
        self.send("ui snap")
        deadline=time.monotonic()+25
        begun=False;crc=0;total=0;window=None;offset=0
        frame=bytearray(128*160*2);covered=bytearray(128*160)
        def put(data):
            nonlocal offset
            x,y,w,h=window
            if offset+len(data)//2>w*h:raise LiveError("Screenshot window overflow")
            for i in range(0,len(data),2):
                j=(y+offset//w)*128+x+offset%w
                frame[2*j:2*j+2]=data[i:i+2]
                covered[j]=1;offset+=1
        def complete():
            if window is not None and offset!=window[2]*window[3]:
                raise LiveError("Incomplete screenshot window")
        while True:
            line=self.read_line(deadline)
            total+=len(line)+1
            if total>262144:raise LiveError("Screenshot exceeds transfer bound")
            if not line.startswith("ui "):continue
            if not begun:
                if line!="ui begin 128 160":raise LiveError("Screenshot refused or invalid header: "+line[:120])
                begun=True;continue
            if line.startswith("ui end "):
                complete()
                if not re.fullmatch(r"ui end [0-9a-f]{4}",line) or int(line[7:],16)!=crc or not all(covered):
                    raise LiveError("Screenshot integrity or coverage failure")
                return bytes(frame)
            m=re.fullmatch(r"ui ([wfp]) ([0-9a-f]+)",line)
            if not m or len(m[2])%2:raise LiveError("Malformed screenshot record")
            op=m[1];raw=bytes.fromhex(m[2])
            if op in ("w","f"):
                complete()
                if len(raw)!=(4 if op=="w" else 6):raise LiveError("Invalid rectangle")
                x,y,w,h=raw[:4]
                if not w or not h or x+w>128 or y+h>160:raise LiveError("Screenshot rectangle out of bounds")
                window=(x,y,w,h);offset=0
                crc=binascii.crc_hqx(op.encode()+raw,crc)
                if op=="f":put(raw[4:]* (w*h))
            else:
                if window is None or len(raw)%2 or not 2<=len(raw)<=64:
                    raise LiveError("Invalid screenshot pixel record")
                crc=binascii.crc_hqx(raw,crc);put(raw)

    def palette(self, command):
        if command=="th ?":
            pat=r"th status id=([0-9]+) custom=([01])"
        elif command=="th reset":
            pat=r"th ok reset"
        elif re.fullmatch(r"th set [0-9a-f]{28} [0-9a-f]{4}",command):
            raw,crc=command.split()[2:]
            if binascii.crc_hqx(bytes.fromhex(raw),0)!=int(crc,16):
                raise LiveError("Invalid palette checksum")
            pat=r"th ok custom"
        else:
            raise LiveError("Unsupported palette command")
        return self.exchange(command,pat,"th")[0]

    def run(self, image, timeout=12.0):
        if not 26<=len(image)<=12288-256 or image[:4]!=b"U2M\x01":
            raise LiveError("Invalid live module image")
        self.exchange(f"um b {len(image):04x}",r"um ok b","um")
        for off in range(0,len(image),48):
            part=image[off:off+48]
            self.exchange(f"um w {off:04x} {part.hex()} {binascii.crc_hqx(part,0):04x}",
                          f"um ok {off:04x}","um")
        # Never retry a run after ambiguous acceptance.
        self.exchange(f"um r {zlib.crc32(image)&0xffffffff:08x}",r"um run","um")
        lines=[];total=0;deadline=time.monotonic()+timeout
        while True:
            line=self.read_line(deadline)
            m=re.fullmatch(r"um end ([0-9a-f]{8})",line)
            if m:return dict(return_value=int(m[1],16),lines=lines)
            if line.startswith("um bad") or line=="um idle":
                raise LiveError("Module execution rejected")
            total+=len(line)+1
            if total>MAX_OUTPUT:
                raise LiveError("Module output exceeds limit")
            if line:lines.append(line)

@contextmanager
def open_uv21(port):
    import serial
    with serial_lock(port):
        p=serial.Serial(port=None,baudrate=115200,timeout=.1,write_timeout=1,exclusive=True)
        p.rts=False;p.dtr=False;p.port=str(port)
        try:
            p.open();p.reset_input_buffer()
            # A fresh CDC connection can lose the first command. Finish
            # any partial input with an empty line before identity probing.
            link=UV21Link(p)
            link.send("")
            time.sleep(.2)
            yield link
        finally:p.close()

def admitted_product(root, ident, expected_manifest_sha256):
    """Trust only the operator-pinned local stage, never a user upload."""
    import flux_catalog_web as catalog
    if ident not in LIVE_IDS:
        raise LiveError("Module not yet admitted for live execution")
    root=Path(root).resolve()
    if not re.fullmatch(r"[0-9a-f]{64}",expected_manifest_sha256 or ""):
        raise LiveError("Live catalog stage is not pinned")
    raw=(root/"catalog.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_manifest_sha256:
        raise LiveError("Live catalog stage changed; review required")
    _,products=catalog.load_stage(root)
    r=products.get((ident,UV21))
    if not r or r["minimum_api_level"]!=1:
        raise LiveError("No admitted U2M build")
    path=(root/r["code_file"]).resolve()
    n=r["code_bytes"]
    if not path.is_relative_to(root) or type(n) is not int or not 0<n<=8192 or path.stat().st_size!=n:
        raise LiveError("Invalid catalog product")
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=r["sha256"]:
        raise LiveError("Module checksum mismatch")
    entry=r["entry_offset"]
    if type(entry) is not int or not 0<=entry<n or entry%2:
        raise LiveError("Invalid module entry")
    return data,entry

def signed_ram_image(code,entry,serial,key):
    from modem.k6mod import siphash24
    if len(key)!=16 or not 0<=entry<len(code) or entry%2 or not 0<serial<=0xffffffff or len(code)+24>12032:
        raise LiveError("Invalid U2M image parameters")
    body=b"U2M\x01"+struct.pack("<HHIBBBB",len(code),entry,serial,1,0,0,0)+code
    return body+struct.pack("<Q",siphash24(key,body))

def next_serial():
    # Serialize against other instances of this adapter, even on different
    # ports. Share the upstream counter path; never reset a radio on rejection.
    path=Path.home()/".config/blowfang/uv21-mod-serial"
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with serial_lock(str(path)):
        try:last=int(path.read_text().strip())
        except FileNotFoundError:last=0
        serial=max(int(time.time()),last+1)
        if not 0<serial<=0xffffffff:raise LiveError("Module serial exhausted")
        import tempfile
        fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".uv21-serial-")
        try:
            with os.fdopen(fd,"w") as f:f.write(str(serial)+"\n")
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        return serial

def run_catalog(port,root,ident,manifest_sha256,key_path):
    code,entry=admitted_product(root,ident,manifest_sha256)
    with open_uv21(port) as link:
        status=link.status()
        if status["stack_spare_bytes"]<2048:
            raise LiveError("Insufficient measured stack margin")
        # Server/operator-selected path only. Never return key or signed image.
        try:key=bytes.fromhex(Path(key_path).expanduser().read_text().strip())
        except (OSError,ValueError):raise LiveError("Configured module key unavailable") from None
        if len(key)!=16:raise LiveError("Configured module key invalid")
        result=link.run(signed_ram_image(code,entry,next_serial(),key))
        result["before"]=status
        result["after"]=link.status()
        result["module"]=ident
        return result

def configuration():
    """Optional operator-managed enablement; no browser-supplied paths."""
    path=Path.home()/".config/flux/uv21-live.json"
    try:
        cfg=json.loads(path.read_text())
        if set(cfg)!={"port","manifest_sha256"} or not re.fullmatch(r"[0-9a-f]{64}",cfg["manifest_sha256"]):
            return None
        if not isinstance(cfg["port"],str) or not cfg["port"].startswith("/dev/serial/by-id/"):
            return None
        return cfg
    except (OSError,ValueError,TypeError,KeyError):return None

def browser_action(action,selected_port,payload,root):
    cfg=configuration()
    if not cfg:
        raise LiveError("UV-21 live browser controls are not enabled on this host")
    if not selected_port or os.path.realpath(selected_port)!=os.path.realpath(cfg["port"]):
        raise LiveError("Select the configured UV-21 cable in Device settings")
    port=cfg["port"]
    if action=="run":
        return run_catalog(port,root,payload.get("module"),cfg["manifest_sha256"],
                           Path.home()/".config/blowfang/k6-mod.key")
    with open_uv21(port) as link:
        status=link.status()
        if action=="status":return status
        if action=="palette":
            from flux_theme_uart import command_from_palette
            command=command_from_palette(payload.get("palette"))
        elif action=="reset-palette":command="th reset"
        else:raise LiveError("Unsupported live action")
        return dict(status=status,ack=link.palette(command),persistent=False)
