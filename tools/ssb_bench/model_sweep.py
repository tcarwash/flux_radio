# model_sweep.py NAME:key=val,... : the same table changes on the PC model of the transmitter, no radio.
# CLIPS=a.wav:b.wav are the speech clips to average over.
import sys, tempfile, pathlib, numpy as np
from scipy.signal import resample_poly
T=str(pathlib.Path(__file__).resolve().parents[2]); sys.path[:0]=[T+'/tests',T+'/tools',T]
import test_ssb_live as t
UP=8
import glob, os
from scipy.io import wavfile
def load(f):
    r,x=wavfile.read(f); x=x.astype(float)
    x=resample_poly(x,16000,r); return np.round(x/abs(x).max()*8000).astype(np.int16)
CLIPS=[load(f)[:64000] for f in os.environ['CLIPS'].split(':')]
def spill(info,q):
    fs=info['rate']*UP; q=q[4000:]; F=np.fft.fftfreq(len(q),1/fs); P=abs(np.fft.fft(q*np.hanning(len(q))))**2
    b=lambda a,c:P[(F>a)&(F<c)].sum()
    w=b(0,3100)
    return [10*np.log10(b(a,c)/w) for a,c in ((-3100,0),(3100,6200),(-6200,-3100),(6200,12000))]
def run(**o):
    with tempfile.TemporaryDirectory() as d:
        info,lib=t.library(pathlib.Path(d),'4829',**o)
        R=[]
        for x in CLIPS:
            g,w=t.commands(lib,x); q=t.on_air(info,g,w)
            R.append(list(t.quality(info,x,q,o.get('lo',300),o.get('hi',2800)))+spill(info,q))
        return np.mean(R,0)
base=dict(bias=-6.0,quiet=116,peak_min=126,hi=2800,comp=0.3)
def show(name,**o):
    r=run(**{**base,**o}); print('%-22s S/D %5.1f opp %5.1f | low %5.1f  +3-6k %5.1f  -3-6k %5.1f  far %5.1f'%(name,*r),flush=True)
for a in sys.argv[1:] or ['base:']:
    n,_,kv=a.partition(':'); show(n,**{k:float(v) if k not in('k','rate','skip','taps','late') else int(v) for k,v in (p.split('=') for p in kv.split(',') if p)})
