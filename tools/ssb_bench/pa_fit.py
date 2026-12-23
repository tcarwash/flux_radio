# Fit the PA loop's model (tools/ssb_paon_model.py) to recordings of c/k6/mod/ssb_pa_dyn.c: dyn_446_1.cf32 and
# dyn_144_1..3.cf32 in the current directory; writes fit_446.json and fit_144.json. A is each band's APCS list.
# The start and end times in align() were read off those recordings: new ones need their own.
import numpy as np,json,sys
from scipy.signal import resample_poly
from scipy.optimize import least_squares
N=8000
A={'144':[68,70,72,74,76,80,84,88,92,96,100,104,108,112,116,120],'446':[58,60,62,63,64,66,68,70,72,74,76,77,78,80,84,88]}
drv=[154,152,146,145,144,138,137,136,130,129,128]
def seq(band):
    x=2463534242; ha=hc=av=c=0; a=np.empty(N); k=np.empty(N,int); M=0xffffffff
    for i in range(N):
        x^=(x<<13)&M; x^=x>>17; x^=(x<<5)&M
        if not ha: av=A[band][x&15]; ha=8+(x>>4&31)
        if not hc:
            c=x>>12&15
            if c>10: c-=11
            hc=1+(x>>16&7)
        ha-=1; hc-=1; a[i]=av; k[i]=c
    return a,k
LV0=np.array([0,-1.6,-3.5,-6.1,-7.2,-8.4,-12,-12.8,-15,-27.5,-30.3])
FS=32000
def capture(p):
    x=np.fromfile(p,np.complex64); fs=1024000
    n=65536; P=sum(abs(np.fft.fft(x[i:i+n]*np.hanning(n)))**2 for i in range(n*8,len(x)-n,n)); f=np.fft.fftfreq(n,1/fs)
    idx=np.flatnonzero(abs(f+270000)<80000); fc=f[idx[np.argmax(P[idx])]]
    q=resample_poly(x*np.exp(-2j*np.pi*fc*np.arange(len(x))/fs),1,32)
    F=np.fft.fft(q); ff=np.fft.fftfreq(len(q),1/FS); F[abs(ff)>6000]=0; q=np.fft.ifft(F)
    return abs(q)**2
def align(pw,band):
    a,k=seq(band); noise=np.median(pw[int(.05*FS):int(.3*FS)])
    cs=np.r_[0,np.cumsum(pw)]
    sm=np.convolve(pw,np.ones(160)/160,'same'); on=np.flatnonzero(sm>max(noise*30,np.percentile(sm,99.5)*.03))
    t0=on[0]/FS
    step=np.diff(LV0[k])
    def score(off,per):
        e=((off+per*np.arange(N+1))*FS).astype(int); 
        if e[-1]>=len(pw) or e[0]<0: return -1e9
        m=10*np.log10((cs[e[1:]]-cs[e[:-1]])/np.maximum(e[1:]-e[:-1],1)+noise)
        d=np.diff(m); return np.dot(d-d.mean(),step)/(np.linalg.norm(d-d.mean())*np.linalg.norm(step))
    off,end=(1.2180,5.3757) if band=='446' else (1.2152,5.3732)
    best=(1,off,(end-off)/N)
    s,off,per=best; e=((off+per*np.arange(N+1))*FS).astype(int)
    return (cs[e[1:]]-cs[e[:-1]])/(e[1:]-e[:-1]), noise, per, s
def load(band,reps):
    a,k=seq(band); R=[align(capture(f'dyn_{band}_{r}.cf32'),band) for r in reps]
    for r in R: print(band,'slot %.1f us, alignment %.2f'%(r[2]*1e6,r[3]))
    return a,k,np.mean([r[0] for r in R],0),np.mean([r[1] for r in R]),np.mean([r[2] for r in R])*1000
KN=np.array([-34.,-24,-18,-12.5,-8.4,-5,0,8])
C,B=200,60
def chunks(v): return np.stack([v[max(i-B,0):max(i-B,0)+C+B] for i in range(0,N,C)])
def sim(q,lv,apc,dt):
    ts,gup,gdn,kb=q[:4]; m=q[4]+np.r_[0,np.cumsum(q[5:12])]
    s=apc[:,0].copy(); b=np.zeros(len(apc)); out=np.empty(apc.shape); h=dt/2; al=1-np.exp(-h/ts)
    for i in range(apc.shape[1]):
        acc=0
        for _ in range(2):
            s+=(apc[:,i]-s)*al
            e=s-np.interp(lv[:,i]+b,KN,m)-kb*b
            b=np.clip(b+h*np.where(e>0,gup,gdn)*e,-25,22); acc=acc+b
        out[:,i]=acc/2
    return out
def fit(band,reps):
    a,k,pw,noise,dt=load(band,reps)
    db=10*np.log10(pw); nf=10**(np.log10(noise))
    G0=np.percentile(db,97)
    AC=chunks(a); DB=chunks(db); K=chunks(k)
    keep=np.ones(AC.shape,bool); keep[1:,:B]=False; keep[0,C:]=False; keep[0,:]=keep[0,:]; keep[0,:C]=True
    mid=(a.min()+np.median(a))/2
    p0=np.r_[2.,.3,.3,.3,a.min()-3,[3]*7,LV0[1:],G0]
    lo=np.r_[.1,.01,.01,0,30,[.05]*7,[-45]*10,G0-30]; hi=np.r_[10,6,6,6,140,[60]*7,[3]*10,G0+30]
    def cost(p):
        lv=np.r_[0,p[12:22]][K]; out=sim(p,lv,AC,dt)+lv+p[22]
        r=10*np.log10(10**(out/10)+nf)-DB
        # weak prior: driver code steps as measured at 446, and the level scale's zero
        return np.r_[r[keep]/3, (p[12:22]-LV0[1:])/3*3, (p[5:12]-np.r_[1,1,3,3,4,5,12])/15]
    q=least_squares(cost,p0,bounds=(lo,hi),loss='soft_l1',diff_step=1e-4,max_nfev=80,x_scale=np.r_[1,.2,.2,.2,4,[3]*7,[2]*10,3])
    lv=np.r_[0,q.x[12:22]][K]; out=sim(q.x,lv,AC,dt)+lv+q.x[22]; r=(10*np.log10(10**(out/10)+nf)-DB)[keep]
    loud=DB[keep]>10*np.log10(nf)+10
    print(band,'dt %.3f ms; model misses by %.1f dB rms (%.1f where strong); floor %.0f peak %.0f'%(dt,np.sqrt(np.mean(r**2)),np.sqrt(np.mean(r[loud]**2)),10*np.log10(nf),G0))
    x=q.x; m=x[4]+np.r_[0,np.cumsum(x[5:12])]
    print(' ts %.2f gup %.3f gdn %.3f kb %.3f'%tuple(x[:4]),'\n m',np.round(m,1),'\n lv',np.round(np.r_[0,x[12:22]],1),'G %.1f'%x[22])
    json.dump(dict(ts=x[0],gup=x[1],gdn=x[2],kb=x[3],m=m.tolist(),lv=[0]+x[12:22].tolist(),G=x[22]),open(f'fit_{band}.json','w'))
fit('446',[1]); fit('144',[1,2,3])
