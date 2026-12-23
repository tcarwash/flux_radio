# Fit the PA loop's model (tools/ssb_paon_model.py) to a recording of c/k6/mod/ssb_pa_dyn.c (SRC=ssb_pa_dyn.c tx.py ... APCS=...):
# pa_fit.py FILE.cf32 CENTRE_HZ APCS. CENTRE_HZ is where the SDR shows the carrier; writes FILE.json for tables_2m.py.
# ONE=1 for a recording made with one driver code (-DONE=154); OFF=start,end skips the search for the timing.
import numpy as np,json,sys
from scipy.signal import resample_poly
from scipy.optimize import least_squares
N=8000; FS=32000
f,c,A=sys.argv[1],float(sys.argv[2]),[int(v) for v in sys.argv[3].split(',')]
M=0xffffffff; x=2463534242; ha=hc=av=cc=0; a=np.empty(N); k=np.empty(N,int)
for i in range(N):
    x^=(x<<13)&M; x^=x>>17; x^=(x<<5)&M
    if not ha: av=A[x&15]; ha=8+(x>>4&31)
    if not hc:
        cc=x>>12&15
        if cc>10: cc-=11
        hc=1+(x>>16&7)
    ha-=1; hc-=1; a[i]=av; k[i]=cc
z=np.fromfile(f,np.complex64); q=resample_poly(z*np.exp(-2j*np.pi*c*np.arange(len(z))/1024000),1,32); pw=abs(q)**2
noise=np.median(pw[int(.1*FS):int(.4*FS)]); sm=np.convolve(pw,np.ones(64)/64,'same'); on=sm>np.percentile(sm,99)/8
nz=np.flatnonzero(sm>noise*20); g=np.flatnonzero(np.diff(nz)>500); m=[nz[0],nz[g[-1]+1]]
print('marks',[round(i/FS,4) for i in m],'max %.1f noise %.1f'%(10*np.log10(sm.max()),10*np.log10(noise)))
t0=m[0]/FS+.0505; per=(m[-1]/FS-.0303-t0)/N; print('slot us %.2f'%(per*1e6))
cs=np.r_[0,np.cumsum(pw)]
def meas(o0,o1):
    e=((np.linspace(t0+o0,t0+per*N+o1,N+1))*FS).astype(int); return 10*np.log10((cs[e[1:]]-cs[e[:-1]])/np.maximum(e[1:]-e[:-1],1)+1e-14)
LV0=np.array([0,-1.6,-3.5,-6.1,-7.2,-8.4,-12,-12.8,-15,-27.5,-30.3])
g=np.zeros(N); v=a[0]; la=np.log(a)
for i in range(N): v+=(a[i]-v)*.3; g[i]=v
def sc(o0,o1): d=np.maximum(meas(o0,o1),-55); return np.corrcoef(d,np.log(g))[0,1]
import os
ONE='ONE' in os.environ
if ONE: k[:]=0
best=(0,*map(float,os.environ['OFF'].split(','))) if 'OFF' in os.environ else max((sc(u,w),u,w) for u in np.arange(-.016,.004,.001) for w in np.arange(-.016,.008,.001))
best=best if 'OFF' in os.environ else max((sc(u,w),u,w) for u in best[1]+np.arange(-.001,.0011,.0002) for w in best[2]+np.arange(-.001,.0011,.0002)); print('align',[round(float(v),4) for v in best])
D=meas(best[1],best[2]); dt=(per*N-best[1]+best[2])/N*1000
KN=np.array([-45,-38,-31,-25,-20,-15,-11,-8,-5.5,-3.5,-2,-1,0,2.])   # dB re level at top APC
C,B=200,60
ch=lambda v:np.stack([v[max(i-B,0):max(i-B,0)+C+B] for i in range(0,N,C)])
AC,DB,K=ch(a),ch(D),ch(k); keep=np.ones(AC.shape,bool); keep[1:,:B]=False; keep[0,C:]=False
top=max(A); n=len(KN)
def sim(p):
    ts,gu,gd,kb,G=p[:5]; mm=top-np.r_[np.cumsum(p[5:5+n-1][::-1])[::-1],0]+p[5+n-2]   # value at 0 dB = top
    lv=np.r_[0,p[5+n-1:]][K]; s=AC[:,0].copy(); b=np.interp(s,mm,KN)-lv[:,0]; out=np.empty(AC.shape); h=dt/4; al=1-np.exp(-h/ts)
    for i in range(AC.shape[1]):
        acc=0
        for _ in range(4):
            s+=(AC[:,i]-s)*al; e=s-np.interp(lv[:,i]+b,KN,mm)-kb*b
            b=np.clip(b+h*np.where(e>0,gu,gd)*e,-60,60); acc=acc+10**((lv[:,i]+b)/10)
        out[:,i]=10*np.log10(acc/4)
    return out+G
nf=noise
def cost(p):
    r=10*np.log10(10**(sim(p)/10)+nf)-DB
    return np.r_[r[keep]/3,(p[5+n-1:]-LV0[1:])/15,(p[3])*2]
d0=np.array([1,2,3,4,5,8,8,12,14,16,20,20,30.]) 
p0=np.r_[1.4,.5,.5,.05,np.percentile(D,98),d0[:n-1],LV0[1:]]
lo=np.r_[.1,.005,.005,-.5,p0[4]-8,[.02]*(n-1),[-45]*10]; hi=np.r_[8,8,8,3,p0[4]+8,[90]*(n-1),[6]*10]
q=least_squares(cost,p0,bounds=(lo,hi),loss='soft_l1',diff_step=1e-4,max_nfev=60,x_scale=np.r_[1,.2,.2,.2,2,[4]*(n-1),[3]*10]); p=q.x
R=(10*np.log10(10**(sim(p)/10)+nf)-DB)[keep]; print('miss rms %.2f median %.2f'%(np.sqrt(np.mean(R**2)),np.median(abs(R))))
mm=top-np.r_[np.cumsum(p[5:5+n-1][::-1])[::-1],0]+p[5+n-2]
print('ts %.2f gu %.3f gd %.3f kb %.3f G %.1f'%tuple(p[:5])); print('KN',KN.tolist()); print('m ',np.round(mm,1).tolist()); print('lv',np.round(p[5+n-1:],1).tolist())
json.dump(dict(ts=p[0],gu=p[1],gd=p[2],kb=p[3],G=p[4],KN=KN.tolist(),m=mm.tolist(),lv=[0]+p[5+n-1:].tolist()),open(f[:-5]+'.json','w'))
