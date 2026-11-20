#!/usr/bin/env python3
# Experimental live RF test, one TX per invocation, no retry. See docs/k6-extra-low-power-lab.md.
import argparse, ctypes as C, numpy as np, threading, serial, struct, json, time
from k6_port_lock import serial_lock
from pathlib import Path
parser=argparse.ArgumentParser(description="One bounded clean CW RF capture")
parser.add_argument("--port", required=True)
parser.add_argument("--stem", required=True, type=Path)
parser.add_argument("--confirm-tx", action="store_true", required=True)
parser.add_argument("--profile", choices=["stable-el","original-el","factory-low","shaped-low","shaped-low-timed","shaped-low-sidetone"], required=True, help="stable-el is a historical name; target 76 is NOT stable in CW")
args=parser.parse_args()
profile={"stable-el":0,"original-el":1,"factory-low":2,"shaped-low":3,"shaped-low-timed":4,"shaped-low-sidetone":5}[args.profile]
stem=args.stem
stem.parent.mkdir(parents=True,exist_ok=True)
if stem.with_suffix('.npy').exists() or stem.with_suffix('.json').exists():
 raise SystemExit('Refusing to overwrite existing capture; move it or choose another combination')
import k6_install as k
l=C.CDLL('librtlsdr.so.0'); p=C.c_void_p()
for n,argtypes in {'open':[C.POINTER(C.c_void_p),C.c_uint32],'set_center_freq':[C.c_void_p,C.c_uint32],'set_sample_rate':[C.c_void_p,C.c_uint32],'set_tuner_gain_mode':[C.c_void_p,C.c_int],'set_tuner_gain':[C.c_void_p,C.c_int],'reset_buffer':[C.c_void_p],'read_sync':[C.c_void_p,C.c_void_p,C.c_int,C.POINTER(C.c_int)],'close':[C.c_void_p]}.items():getattr(l,'rtlsdr_'+n).argtypes=argtypes
assert l.rtlsdr_open(C.byref(p),0)==0
for fn,v in [('set_center_freq',433750000),('set_sample_rate',1024000),('set_tuner_gain_mode',1),('set_tuner_gain',0)]:assert getattr(l,'rtlsdr_'+fn)(p,v)==0
assert l.rtlsdr_reset_buffer(p)==0
chunks=[]; ready=threading.Event(); done=threading.Event(); errors=[]
def capture():
 try:
  b=C.create_string_buffer(262144); got=C.c_int()
  for i in range(64):
   assert l.rtlsdr_read_sync(p,b,len(b),C.byref(got))==0
   chunks.append(np.frombuffer(b.raw[:got.value],dtype=np.uint8).copy())
   if i==7: ready.set()
 except Exception as e:errors.append(e)
 finally:done.set()
try:
 with serial_lock(args.port), serial.Serial(args.port,115200,timeout=.005,exclusive=True) as port:
  c=k.open_cable(port,print,8); assert c
  c.timeout=12
  flags=c.calls([(0x7c,1,b'')],retries=0)[0]
  stage,boot,checks,mapping,feature=struct.unpack('<5I',c.calls([(0x7c,2,b'')],retries=0)[0])
  if len(flags)!=4 or flags[:3]!=bytes([0,0,1]) or (stage,boot&3,checks,mapping&3,feature)!=(4,2,0x307,2,1):
   c.end()
   raise RuntimeError('CW readiness changed in legacy session; refusing TX')
  def health():
   t,v,cv=struct.unpack('<3i',c.calls([(0x68,0,b'')],retries=0)[0])
   if t<=0 or v<=0:raise RuntimeError('Invalid MCU health ADC')
   return dict(temp_sum=t,vref_sum=v,temp_index=t/v,battery_cv=cv)
  try:
   before=health()
  except Exception:
   c.end();raise
  print('Pre-TX health:',before,flush=True)
  t=threading.Thread(target=capture);t.start()
  try:
   assert ready.wait(5) and not done.is_set() and not errors
   raw=np.concatenate(chunks[:8]); z=(raw[::2].astype('f')-127.5)+1j*(raw[1::2].astype('f')-127.5); n=8192; a=z[:len(z)//n*n].reshape(-1,n); spec=np.mean(abs(np.fft.fftshift(np.fft.fft(a*np.hanning(n),axis=1),axes=1))**2,axis=0); f=np.fft.fftshift(np.fft.fftfreq(n,1/1024000)); peak=10*np.log10(spec[abs(f+275000)<55000].max()/np.median(spec)); print('Baseline channel peak dB above median:',peak,flush=True)
   if peak>18:raise RuntimeError('Channel appears occupied; not sending')
   print('SDR recording; sending exactly one CW ID request',flush=True)
   result=struct.unpack('<i',c.calls([(0x7c,3,struct.pack('<IBB',433500000,20,profile)+b'AG7SU')],retries=0)[0])[0]
   print('Radio result:',result,flush=True)
   after=health()
   print('Post-TX health:',after,flush=True)
   stem.with_suffix('.json').write_text(json.dumps(dict(health_before=before,health_after=after,text='AG7SU',wpm=20,profile=args.profile,frequency=433500000,center=433750000,rate=1024000,gain=0,result=result,baseline_peak_db=float(peak)),indent=2))
   assert result>=0

  finally:
   c.end();t.join();np.save(stem.with_suffix('.npy'),np.concatenate(chunks)); print('Capture saved; chunks:',len(chunks),'errors:',errors,flush=True)
finally:l.rtlsdr_close(p)
