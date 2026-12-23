# score.py CAPTURE.cf32 70|2m: wanted tones against everything else, in dB, for a recording of tones.wav (tones.py).
# The two carrier offsets are the bench K6 against its own RTL-SDR.
import numpy as np,sys
from scipy.signal import resample_poly
MT=[410,590,870,1150,1520,1930,2340]; SETS={'multi':MT,'two':[700,1900],'one':[1000]}
def score(p,band):
    c=-260282 if band=='2m' else -281782
    x=np.fromfile(p,np.complex64); q=resample_poly(x*np.exp(-2j*np.pi*c*np.arange(len(x))/1024000),1,32); fs=32000
    n=8192; f=np.fft.fftfreq(n,1/fs); w=np.blackman(n); df=fs/n
    noise=np.mean([abs(np.fft.fft(q[i:i+n]*w))**2 for i in range(0,int(.45*fs)-n,n//4)],0)
    Ps=[abs(np.fft.fft(q[i:i+n]*w))**2 for i in range(0,len(q)-n,n//4)]
    inband=(f>250)&(f<2900); tot=np.array([P[inband].sum() for P in Ps]); big=tot>np.percentile(tot,95)/10
    idx={k:np.array([int(round(h/df)) for h in v]) for k,v in SETS.items()}
    def fit(P,name):
        best=(0,0)
        for d in range(-75,76):   # +-160 Hz
            m=np.zeros(n,bool)
            for i in idx[name]+d: m[i-4:i+5]=True
            parts=[P[i+d-4:i+d+5].sum() for i in idx[name]]
            if min(parts)<.03*max(parts): continue
            s=P[m].sum()/P[inband|m].sum()
            if s>best[0]: best=(s,d,m)
        return best
    res={k:[] for k in SETS}
    for P,b in zip(Ps,big):
        if not b: continue
        fits={k:fit(P,k) for k in SETS}
        # the right pattern is the one that explains the block with the fewest tones
        for k in ('one','two','multi'):
            if fits[k][0]>.6:
                s,d,m=fits[k]; res[k].append((10*np.log10(P[m&(f>0)].sum()/(P[inband&~m].sum()+1e-20)),d*df,P[(abs(f)>=3000)&(abs(f)<6000)].sum()/P[inband].sum(),P[(f<-250)&(f>-2900)].sum()/P[inband].sum(),P[inband].sum())); break
    out={}
    for k,v in res.items():
        v=np.array(v)
        if len(v)>4:
            top=v[v[:,4]>np.median(v[:,4])/4]
            out[k]=np.median(top[:,0]); out[k+'_off']=np.median(top[:,1])
            if k=='multi': out['spill']=-10*np.log10(np.median(top[:,2])); out['opp']=-10*np.log10(np.median(top[:,3])); out['nm']=len(v)
    lv=10*np.log10(tot); ref=np.percentile(lv,95); keyed=lv>10*np.log10(noise[inband].sum())+3
    out['quiet']=ref-np.percentile(lv[keyed],6) if keyed.any() else 0
    return out
def fmt(o): return '  '.join('%s %.1f'%(k,o[k]) for k in ('multi','two','one','quiet','spill','opp') if k in o)+'  (n=%d off %.0f)'%(o.get('nm',0),o.get('multi_off',0))
if __name__=='__main__': print(fmt(score(sys.argv[1],sys.argv[2])))
