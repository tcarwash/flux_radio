# dec.py air.cf32 ... : packets out of the RTL-SDR recording (CRC-checked), then the stock Sotto decoder -> wav
import sys, subprocess, wave, numpy as np
from pathlib import Path
from scipy.signal import resample_poly
G='/storage5/dev/flux-sotto-voice-build-gate-20261223'; sys.path[:0]=[G+'/tools',G]
from k6_fsk_sotto_sync_rx import find_frames
from k6_sotto_virtual_link import decode_session
DEC='/storage5/dev/sotto-upstream-review/c/fixed/sotto_dec_fx'
for f in sys.argv[1:]:
    x=np.fromfile(f,np.complex64); n=np.arange(len(x)); x=x*np.exp(2j*np.pi*n*250000/1024000)
    y=resample_poly(x,1,8); fs=128000
    p=np.abs(y)**2; k=fs//100; e=p[:len(p)//k*k].reshape(-1,k).mean(1); on=e>e.max()/30
    seg=y[max(0,on.argmax()*k-2000):(len(on)-on[::-1].argmax())*k+4000]
    q=seg[1:]*np.conj(seg[:-1]); off=np.angle(np.mean(q))*fs/2/np.pi; seg=seg*np.exp(-2j*np.pi*off*np.arange(len(seg))/fs)
    r=find_frames(seg,fs=fs,payload_bytes=66,unpack_packet=lambda b:(lambda s:dict(msg_id=0,seq=0,frames=[]) if s['valid'] else None)(decode_session([b])[1]))
    good=[bytes.fromhex(c['raw_payload_hex']) for c in r['packets'] if c['crc_ok']]
    codec,ses=decode_session(good)
    from modem import pager
    V=[]
    for g in good:
        for o in (0,2):
            q=bytes(a^b for a,b in zip(g[o:o+64],pager.pn9(64)))
            if len(q)==64 and pager.crc16_ccitt(q[:62])==int.from_bytes(q[62:],'big'): V.append(q)
    print('  kinds',''.join('B' if v[:3]==b'\xe2\x01\x01' else 'E' if v[:3]==b'\xe2\x01\x02' else 'v' for v in V),'seq',[v[1] for v in V if v[0]==0xa9])
    codec=codec or b''.join(v[6:6+6*v[5]] for v in V if v[0]==0xa9)
    if 1: print(f,'on %.2f s'%(on.sum()/100),'offset %.0f Hz'%off,'peak/quiet dB %.0f'%(10*np.log10(e.max()/np.percentile(e,5))),'frames',r['frames_found'],'crc ok',len(good),ses,'codec bytes',len(codec))
    print('  separation',sorted({c['frequency_separation_hz'] for c in r['packets']})[:3])
    if codec:
        o=subprocess.run([DEC,'-1200','-','-'],input=codec,capture_output=True).stdout; a=np.frombuffer(o,'<i2'); w=wave.open(f.replace('.cf32','.wav'),'w'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(o); w.close()
        v=a.astype(float); b=v[:len(v)//160*160].reshape(-1,160).std(1); print('  audio %.2f s rms %.1f dBFS, loud blocks %.1f, quiet %.1f'%(len(a)/8000,*(20*np.log10(z/32768+1e-9) for z in (v.std(),np.percentile(b,90),np.percentile(b,10)))))
