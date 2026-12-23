# 2 m block of ssb_usb_tables.h from the fit of the PA loop at 144.25 (fit_144.json): tables_2m.py [peak_dB] [emph] [late]; 3 1 8 as shipped
import json,re,sys,numpy as np
from pathlib import Path
H=Path(__file__).resolve().parents[2]/'c/k6/mod/ssb_usb_tables.h'
f=json.loads((Path(__file__).resolve().parent/'fit_144.json').read_text())
pk=float(sys.argv[1]) if len(sys.argv)>1 else 3.0
emph=float(sys.argv[2]) if len(sys.argv)>2 else 1.0
KN=[-34,-24,-18,-12.5,-8.4,-5,0,8]
total=lambda L: np.clip(np.interp(L,KN,f['m'])+f['kb']*L,54,127)   # APC target that holds level L
rate,dt,sub=4000,0.25,0.125
ahead=8; span=17
w=np.hanning(9); w=np.r_[np.zeros(4),w/w.sum(),np.zeros(4)]; pad=np.r_[0,w,0]
t=np.round(4096*(w+emph*f['ts']/(2*dt)*(pad[2:]-pad[:-2]))).astype(int); t[ahead]+=4096-t.sum()
q12=lambda v:int(round(4096*v)); q8=lambda v:int(round(256*v))
old=H.read_text()
base=old.split('\n/* 2 m')[0].rstrip('\n')+'\n'
# the 70 cm values, kept from the current header (base) or its band switches
def v70(k):
    m=re.search(r'^#define %s \(s->vhf \? .*? : (.*)\)$'%k,old,re.M)
    if m: return m.group(1)
    m=re.search(r'^#define %s (.*)$'%k,old,re.M); return m.group(1)
keys=('SL_APC_MAX','SL_REST_APC','SL_KB','SL_UP','SL_DOWN','SL_TS','SL_BIAS','SL_TRIM','SL_LATE')
u={k:v70(k) for k in keys}
for k in keys: base=re.sub(r'^#define %s .*\n'%k,'',base,flags=re.M)
floor=pk-28
late=int(sys.argv[3]) if len(sys.argv)>3 else 8
v={'SL_APC_MAX':127,'SL_REST_APC':int(round(float(total(floor)))),'SL_KB':0,'SL_UP':q12(sub*f['gup']),'SL_DOWN':q12(sub*f['gdn']),
   'SL_TS':q12(1-np.exp(-sub/f['ts'])),'SL_BIAS':'(%d)'%q8(pk),'SL_TRIM':'(0)','SL_LATE':'%du'%late}
arr=lambda n,x:'static const int16_t %s[] = {%s};\n'%(n,', '.join(str(int(q)) for q in x))
add=('\n/* 2 m: the same voice path on its own model of the PA, fitted on the bench K6 at 144.25 MHz. The\n'
     ' * driver codes hardly change the level there, so one code goes out and the APC target alone carries\n'
     ' * the voice: the map is the whole target for a level (so no gate bias term). */\n#define SL_BANDS 1\n'
     '#define SL_2M(hz) ((hz) >= 144000000u && (hz) <= 148000000u)\n'
     +arr('sl_map_2m',[q8(float(total(i-40))) for i in range(50)])+arr('sl_smooth_2m',t)
     +'#define SL_MAP (s->vhf ? sl_map_2m : sl_map)\n#define SL_SMOOTH (s->vhf ? sl_smooth_2m : sl_smooth)\n'
     +'#define SL_DRV(c) (s->vhf ? sl_drv[0] : sl_drv[c])\n#define SL_LV(c) (s->vhf ? 0 : sl_lv[c])\n#define SL_PM(c) (s->vhf ? sl_pm[0] : sl_pm[c]) /* the phase of the code that is sent */\n'
     +'#define SL_FLOOR (s->vhf ? (%d) : sl_lv[SL_CODES - 1] + SL_BIAS)\n'%q8(floor)
     +''.join('#define %s (s->vhf ? %s : %s)\n'%(k,v[k],u[k]) for k in keys))
H.write_text(base+add)
print('rest apc',v['SL_REST_APC'],'apc at peak %.0f'%total(pk))
