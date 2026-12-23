# tables_2m.py FIT.json [emph=1] [late=8] [head=230] [span=25] [trim=0] [clip=] : writes the 2 m block and the
# 70 cm full-power switch of c/k6/mod/ssb_usb_tables.h from pa_fit.py's fit
import json,re,sys,numpy as np
from pathlib import Path
H=Path(__file__).resolve().parents[2]/'c/k6/mod/ssb_usb_tables.h'; f=json.load(open(sys.argv[1])); o=dict(a.split('=') for a in sys.argv[2:])
g=lambda k,d: float(o.get(k,d))
emph,late,head,span,wid=g('emph',1),int(g('late',8)),int(g('head',230)),g('span',25),int(g('wid',9))
total=lambda L: np.clip(np.interp(L,f['KN'],f['m'])+f['kb']*np.asarray(L),g('floor',72),252)
dt,sub,ahead=.25,.125,8
w=np.hanning(wid+2)[1:-1]; pad0=(17-wid)//2; w=np.r_[np.zeros(pad0),w/w.sum(),np.zeros(pad0)]; pad=np.r_[0,w,0]
t=np.round(4096*(w+emph*f['ts']/(2*dt)*(pad[2:]-pad[:-2]))).astype(int); t[ahead]+=4096-t.sum()
q12=lambda v:int(round(4096*v)); s=H.read_text()
def v70(k):
    m=re.search(r'^#define %s \(s->vhf \? .*? : (.*)\)( .*)?$'%k,s,re.M) or re.search(r'^#define %s (.*)$'%k,s,re.M); return m.group(1)
keys=('SL_APC_MAX','SL_REST_APC','SL_KB','SL_UP','SL_DOWN','SL_TS','SL_BIAS','SL_TRIM','SL_LATE','SL_PEAK_MIN','SL_QUIET','SL_COMP','SL_CLIP')
u={k:v70(k) for k in keys}; u['SL_APC_MAX']='(s->cap < 88 ? s->cap : 88)'
base=s.split('\n/* 2 m')[0].rstrip('\n')+'\n'
for k in keys: base=re.sub(r'^#define %s .*\n'%k,'',base,flags=re.M)
v=dict(u); v.update({'SL_APC_MAX':'s->cap','SL_REST_APC':int(round(float(total(-span)))),'SL_KB':0,'SL_UP':q12(sub*f['gu']),'SL_DOWN':q12(sub*f['gd']),
  'SL_TS':q12(1-np.exp(-sub/f['ts'])),'SL_BIAS':'s->top','SL_TRIM':'(%d)'%round(256*g('trim',0)),'SL_LATE':'%du'%late})
for k in ('comp','clip','quiet'):
    if k in o: v['SL_'+k.upper()]=int(o[k])
arr=lambda n,x:'static const int16_t %s[] = {%s};\n'%(n,', '.join(str(int(q)) for q in x))
add=('\n/* 2 m: the same voice path on its own model of the PA, fitted on the bench K6 at 144.25 MHz up to FM\'s full\n'
 ' * power. The driver codes hardly change the level there, so one code goes out and the APC target alone carries the\n'
 ' * voice: the map (in Q7) is the whole target for a level, 0 dB being what a target of 180 gives. The voice\'s\n'
 ' * peaks go to SL_HEAD / 256 of the target that FM would use, which leaves the APC room to hurry. */\n#define SL_BANDS 1\n'
 '#define SL_2M(hz) ((hz) >= 144000000u && (hz) <= 148000000u)\n#define SL_HEAD %d\n#define SL_MAP_SHIFT (s->vhf ? 1 : 0)\n'%head
 +arr('sl_map_2m',[round(128*float(total(i-40))) for i in range(50)])+arr('sl_smooth_2m',t)
 +'#define SL_MAP (s->vhf ? sl_map_2m : sl_map)\n#define SL_SMOOTH (s->vhf ? sl_smooth_2m : sl_smooth)\n'
 '#define SL_DRV(c) (s->vhf ? sl_drv[0] : sl_drv[c])\n#define SL_LV(c) (s->vhf ? 0 : sl_lv[c])\n#define SL_PM(c) (s->vhf ? sl_pm[0] : sl_pm[c]) /* the phase of the code that is sent */\n'
 +'#define SL_FLOOR (s->vhf ? (%d) : sl_lv[SL_CODES - 1] + SL_BIAS)\n'%round(-256*span)
 +''.join('#define %s (s->vhf ? %s : %s)\n'%(k,v[k],u[k]) if str(v[k])!=str(u[k]) else '#define %s %s\n'%(k,u[k]) for k in keys))
tail=s[s.index('\n#ifndef SL_FULL\n')+1:]
H.write_text(base+add+tail); print('rest',v['SL_REST_APC'],'map -20..3',[round(float(total(x))) for x in (-25,-20,-15,-10,-6,-3,0,3)])
