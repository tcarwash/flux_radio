"""Host-side fail-closed research page installer; no serial I/O."""
import json,os,shutil,struct
from pathlib import Path
import pytest
from k6_live_system_provision import BASE,install,load_pages
from k6_install import InstallError

@pytest.fixture
def artifacts():
    d=os.environ.get('K6_SIM_FOURPACK_BANK')
    if not d:pytest.skip('set matching research bank')
    return Path(d)

class Link:
    wire_v2=True
    timeout=1.
    def __init__(self,identity,bank,fail=None):
        self.identity=identity;self.bank=bank;self.fail=fail;self.calls=[]
    def module_capabilities(self):
        return dict(build_id=self.identity,scanner=True,designer=True,cable_only=True)
    def info(self):return dict(arena=11776,protocol=5)
    def status(self):return dict(standby_idle=True,transmitting=False)
    def request_v2(self,c,a,b):
        self.calls.append((c,a,b))
        if self.fail==c:raise InstallError('injected lost reply')
        return b'' if c==0x89 else struct.pack('<i',a if c==0x8a else 0)
    def read(self,a,n):
        assert a==BASE
        return self.bank[:n]

def test_exact_pages_and_no_retry(artifacts):
    r,identity,pages,bank=load_pages(artifacts)
    l=Link(identity.hex(),bank)
    assert install(l,artifacts)['verified']
    assert l.calls[0]==(0x88,0,identity) and l.calls[-1]==(0x8b,0,b'')
    assert sum(c==0x8a for c,_,_ in l.calls)==5 and l.timeout==1.
    l=Link(identity.hex(),bank,fail=0x8a)
    with pytest.raises(InstallError,match='uncertain'):install(l,artifacts)
    assert sum(c==0x8a for c,_,_ in l.calls)==1
    assert not any(c==0x8b for c,_,_ in l.calls) and l.timeout==1.
    l=Link('wrong',bank)
    with pytest.raises(InstallError,match='does not match'):install(l,artifacts)
    assert not l.calls
    l=Link(identity.hex(),b'\xff'*len(bank))
    with pytest.raises(InstallError,match='readback mismatch'):install(l,artifacts)
    assert sum(c==0x8b for c,_,_ in l.calls)==1

def test_bad_page_prevents_begin(artifacts,tmp_path):
    d=tmp_path/'bad';shutil.copytree(artifacts,d)
    r,identity,pages,bank=load_pages(d)
    p=d/'page18.k6s';b=bytearray(p.read_bytes());b[-1]^=1;p.write_bytes(b)
    l=Link(identity.hex(),bank)
    with pytest.raises(ValueError,match='digest'):install(l,d)
    assert not l.calls
