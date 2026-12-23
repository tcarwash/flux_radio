# tx.py HZ AUDIO.wav OUT.cf32 DEFINE=...: load a module, play AUDIO into the mic over the cable, record the RTL-SDR.
# TRANSMITS: dummy load only. SRC picks another module, RG the SDR gain.
import sys,time,fcntl,threading,subprocess,numpy as np,SoapySDR
from SoapySDR import SOAPY_SDR_RX as RX, SOAPY_SDR_CF32 as CF
from types import SimpleNamespace
from pathlib import Path
W=str(Path(__file__).resolve().parents[2]); sys.path[:0]=[W+'/tools',W]
from k6_install import Serials
from k6_live import LiveLink,open_port,serial_lock
from k6_tx27b_idle_bench import bench_lock
from modem import k6mod
import glob,os
P=os.environ['K6_PORT']   # /dev/serial/by-id/... of the radio's AIOC cable
tty=os.path.basename(os.path.realpath(P)); usb=Path(os.path.realpath(f'/sys/class/tty/{tty}/device')).parent
card=os.path.basename(glob.glob(f'{usb}/*/sound/card*')[0])[4:]
hz=int(float(sys.argv[1])); wav,out=sys.argv[2:4]
code,entry=k6mod.build(W+'/c/k6/mod/'+os.environ.get('SRC','ssb_usb.c'),cflags=k6mod.CFLAGS+['-D'+d for d in sys.argv[4:]]+[f'-I{W}/c/k6/mod'])
d=SoapySDR.Device('driver=rtlsdr'); d.setSampleRate(RX,0,1024000); d.setFrequency(RX,0,hz+250000); d.setGainMode(RX,0,False); d.setGain(RX,0,float(os.environ.get("RG","19.7")))
got=[]; stop=threading.Event()
def cap():
    s=d.setupStream(RX,CF); d.activateStream(s); b=np.empty(65536,np.complex64)
    while not stop.is_set():
        r=d.readStream(s,[b],len(b),timeoutUs=1000000).ret
        if r>0: got.append(b[:r].copy())
    d.deactivateStream(s); d.closeStream(s)
with bench_lock(), serial_lock(P,operation='SSB cards test'):
    with open_port(SimpleNamespace(port=P)) as port:
        link,serials=LiveLink(port),Serials()
        st=link.tune(hz); assert st['standby_idle'] and not st['transmitting']
        if 29 in link.library_directory():
            serials.advance_after(link.serial_watermark()); link.mutate_library(k6mod.image(b'K6ERASE',0,serials.next(),None,level=1,lib=29,remove=True))
        serials.advance_after(link.serial_watermark()); link.mutate_library(k6mod.image(code,entry,serials.next(),None,level=7,lib=29))
        print('module',len(code),'slots',sorted(link.library_directory()))
        th=threading.Thread(target=cap); th.start(); time.sleep(.5)
        play=subprocess.Popen(['aplay','-q','-D',f'plughw:{card},0',wav],stderr=subprocess.DEVNULL); time.sleep(.3)
        heard=[]
        try: res=link.run_module(29,timeout=45,allow_higher_api=True,on_report=heard.append)
        except Exception as e: res=dict(result=None,error=repr(e))
        time.sleep(.5); stop.set(); th.join(5); play.terminate()
        s=link.status(); print('result',res.get('result'),res.get('error'),heard[:4],'tx',s['transmitting'],'vfo',s['vfos'][0]['hz'])
np.concatenate(got).tofile(out)
