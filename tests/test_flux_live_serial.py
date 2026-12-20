import binascii
import hashlib
import json
import re
import struct
import zlib
import pytest
import flux_live_serial as live
import flux_catalog_web as catalog

class Cable:
    def __init__(self, bad=None):
        self.rx=bytearray()
        self.commands=[]
        self.data=bytearray()
        self.bad=bad
        self.run_count=0

    @property
    def in_waiting(self):return len(self.rx)

    def read(self,n):
        b=bytes(self.rx[:min(n,7)])
        del self.rx[:len(b)]
        return b

    def flush(self):pass

    def write(self,raw):
        cmd=raw.decode().strip()
        self.commands.append(cmd)
        if cmd=="um ?":out="flux health adc=2500\r\num abi=2 room=3000 stk=0918"
        elif cmd=="fs ?":out="fs status build=flux-1fedbb13 base=160000 end=1e0000 readonly=1 stk=0918"
        elif cmd.startswith("um b "):
            self.data.clear();out="um ok b"
        elif cmd.startswith("um w "):
            _,_,off,hexdata,crc=cmd.split()
            data=bytes.fromhex(hexdata)
            assert int(off,16)==len(self.data)
            assert binascii.crc_hqx(data,0)==int(crc,16)
            self.data.extend(data)
            out="um ok ffff" if self.bad=="offset" else "um ok "+off
        elif cmd.startswith("um r "):
            self.run_count+=1
            assert int(cmd.split()[2],16)==zlib.crc32(self.data)&0xffffffff
            out="um bad tag at=fffffffc" if self.bad=="tag" else "um run\r\nFlux RX 1a326a20 chip 4829\r\num end 00004829"
        elif cmd.startswith("th set "):out="th ok custom"
        elif cmd=="th ?":out="th status id=0 custom=1"
        elif cmd=="th reset":out="th ok reset"
        else:raise AssertionError(cmd)
        self.rx.extend((out+"\r\n").encode())

def test_identification_and_exact_upload():
    c=Cable();link=live.UV21Link(c)
    s=link.status()
    assert s["target"]==live.UV21 and s["arena_bytes"]==12288 and s["stack_spare_bytes"]==2328
    code=bytes(range(120))
    image=live.signed_ram_image(code,0,123,bytes(range(16)))
    from modem.k6mod import siphash24
    assert image[:4]==b"U2M\x01"
    assert image[16:-8]==code
    assert struct.unpack("<Q",image[-8:])[0]==siphash24(bytes(range(16)),image[:-8])
    result=link.run(image)
    assert c.data==image and c.run_count==1
    assert result==dict(return_value=0x4829,lines=["Flux RX 1a326a20 chip 4829"])

@pytest.mark.parametrize("bad,expected", [("offset",0),("tag",1)])
def test_refusal_never_retries_run(bad,expected):
    c=Cable(bad);link=live.UV21Link(c)
    image=live.signed_ram_image(bytes(90),0,1,bytes(16))
    with pytest.raises(live.LiveError):link.run(image)
    assert c.run_count==expected

def test_palette_only_complete_checked_command():
    c=Cable();link=live.UV21Link(c)
    raw=bytes(range(14))
    assert link.palette(f"th set {raw.hex()} {binascii.crc_hqx(raw,0):04x}")=="th ok custom"
    assert link.palette("th ?")=="th status id=0 custom=1"
    for bad in ("fs run 00","th reset\num b 0020","th set "+raw.hex()+" 0000"):
        count=len(c.commands)
        with pytest.raises(live.LiveError):link.palette(bad)
        assert len(c.commands)==count

def test_stage_hash_and_scope(tmp_path):
    code=b"\x2a\x20\x70\x47"
    (tmp_path/"code.bin").write_bytes(code)
    m={"schema":1,"kind":"flux-unified-source-catalog","signed":False,"installable":False,
       "ready_for_radio":False,"targets":list(catalog.TARGETS),"curated_k6":[],
       "modules":[{"id":"shared:rx_status","targets":{live.UV21:{"minimum_api_level":1}}}],
       "products":[dict(id="shared:rx_status",target=live.UV21,module_magic="U2M",loader_abi=2,
                         minimum_api_level=1,code_file="code.bin",code_bytes=4,entry_offset=0,
                         sha256=hashlib.sha256(code).hexdigest())]}
    raw=json.dumps(m).encode();(tmp_path/"catalog.json").write_bytes(raw)
    digest=hashlib.sha256(raw).hexdigest()
    assert live.admitted_product(tmp_path,"shared:rx_status",digest)==(code,0)
    with pytest.raises(live.LiveError):live.admitted_product(tmp_path,"uv21:hello",digest)
    with pytest.raises(live.LiveError):live.admitted_product(tmp_path,"shared:rx_status","0"*64)
    (tmp_path/"code.bin").write_bytes(b"bad!")
    with pytest.raises(live.LiveError):live.admitted_product(tmp_path,"shared:rx_status",digest)

def test_browser_refuses_unconfigured_or_wrong_port(monkeypatch,tmp_path):
    monkeypatch.setattr(live,"configuration",lambda:None)
    with pytest.raises(live.LiveError,match="not enabled"):live.browser_action("status","/dev/ttyACM2",{},tmp_path)
    monkeypatch.setattr(live,"configuration",lambda:{"port":"/dev/serial/by-id/test","manifest_sha256":"0"*64})
    with pytest.raises(live.LiveError,match="configured UV-21 cable"):live.browser_action("status","/dev/ttyACM9",{},tmp_path)

def test_identity_retry_only_on_timeout(monkeypatch):
    link=live.UV21Link(None)
    calls=[]
    def exchange(cmd,pattern,prefix):
        calls.append(cmd)
        if len(calls)==1:raise live.LiveTimeout("missing response")
        value={"um ?":"um abi=2 room=3000 stk=0918","fs ?":"fs status build=flux-743e8890 base=160000 end=1e0000 readonly=1 stk=0918"}[cmd]
        return re.fullmatch(pattern,value)
    monkeypatch.setattr(link,"exchange",exchange)
    monkeypatch.setattr(link,"send",lambda cmd:calls.append(cmd))
    monkeypatch.setattr(live.time,"sleep",lambda _:None)
    assert link.status()["build"]=="flux-743e8890"
    assert calls==["um ?","","um ?","fs ?"]
    calls.clear()
    def reject(cmd,pattern,prefix):
        calls.append(cmd)
        raise live.LiveError("rejected")
    monkeypatch.setattr(link,"exchange",reject)
    with pytest.raises(live.LiveError,match="rejected"):link.status()
    assert calls==["um ?"]
