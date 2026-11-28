"""Opt-in, single-owner, receive-only IQ capture jobs for local Flux Catalog.

Off by default at the Flask route. The owner must explicitly confirm each
capture. The physical capture tool owns the canonical serial lock and manages
its UART session; jobs never start rigctld, key PTT, or flash firmware.
"""
from __future__ import annotations

from pathlib import Path
import secrets
import tempfile
import threading
import time
from types import SimpleNamespace


class IQCaptureJobs:
    def __init__(self, *, runner=None, analyzer=None, rechecker=None):
        self._guard = threading.Lock()
        self._job = None
        self._runner = runner
        self._analyzer = analyzer
        self._rechecker = rechecker

    @staticmethod
    def _public(job):
        return {k:v for k,v in job.items() if k not in ('owner','thread','port')}

    def unsafe_active(self):
        with self._guard:
            job=self._job
            return bool(job and (job['phase'] in ('preflight','capturing','uncertain') or
                                 job['thread'].is_alive()))

    def current(self, owner):
        with self._guard:
            if not self._job or self._job['owner']!=owner:
                return {'phase':'idle'}
            return self._public(self._job)

    def snapshot(self, owner, job_id):
        with self._guard:
            if (not self._job or self._job['owner'] != owner or
                    self._job['id'] != job_id):
                raise KeyError('Unknown IQ capture job')
            return self._public(self._job)

    def start(self, *, owner: str, port: str, hz: int, ms: int = 1200, fm: bool = False):
        if not owner or not port:
            raise ValueError('Choose a USB serial device first')
        if (type(hz) is not int or hz % 10 or
                not (136_000_000 <= hz <= 174_000_000 or 400_000_000 <= hz <= 480_000_000)):
            raise ValueError('IQ capture frequency must be in the supported VHF/UHF range at 10 Hz resolution')
        if type(ms) is not int or not 500 <= ms <= 3000:
            raise ValueError('Choose a capture duration between 500 and 3000 ms')
        if type(fm) is not bool:
            raise ValueError('Invalid FM preview selection')
        with self._guard:
            if self._job and (self._job['phase'] in ('preflight','capturing','uncertain') or
                              self._job['thread'].is_alive()):
                raise RuntimeError('An IQ capture is active or its radio state is unresolved; recheck before retrying')
            job={'id':secrets.token_urlsafe(18),'owner':owner,'port':port,'hz':hz,
                 'ms':ms,'fm_requested':fm,'phase':'preflight',
                 'message':'Preparing exclusive RX-only serial capture…',
                 'result':None,'error':None,'started':time.time(),'ended':None}
            thread=threading.Thread(target=self._run,args=(job,),daemon=True,
                                    name='flux-catalog-iq-capture')
            job['thread']=thread
            self._job=job
            thread.start()
            return self._public(job)

    def _set(self,job,**values):
        with self._guard:
            if self._job is job:job.update(values)

    def _run(self,job):
        try:
            from k6_iq_capture import capture
            from k6_iq_view import analyze
            runner = self._runner or capture
            analyzer = self._analyzer or analyze
            with tempfile.TemporaryDirectory(prefix='flux-catalog-iq-') as folder:
                path=Path(folder)/'capture'
                a=SimpleNamespace(port=job['port'],hz=job['hz'],ms=job['ms'],mix=16927,
                                  raw=False,ratio=8,bits=8,baud=500000,output=path)
                self._set(job,phase='capturing',message='RX-only capture is running; serial cable reserved. Do not disconnect.')
                rc=runner(a)
                if rc != 0:
                    raise ValueError('IQ capture reported missing samples, UART faults or unverified statistics')
                result=analyzer(path.with_suffix('.npz'),path.with_suffix('.json'),fm=job['fm_requested'])
            self._set(job,phase='complete',result=result,
                      message='Verified IQ capture analyzed. Receiver control and RF playback were not validated.')
        except Exception as exc:
            # If the cable protocol began, an exception may leave the device
            # waiting for power-cycle/restart. Do not infer completed cleanup.
            self._set(job,phase='uncertain',error=str(exc),
                      message='Capture did not finish cleanly. Inspect the radio and run read-only recheck before retrying.')
        finally:
            self._set(job,ended=time.time())

    def recheck(self,owner,port):
        with self._guard:
            job=self._job
            if (not job or job['owner'] != owner or job['port'] != port or
                    job['phase'] != 'uncertain' or job['thread'].is_alive()):
                raise RuntimeError('No finished uncertain capture is available for recheck')
        if self._rechecker is not None:
            status=self._rechecker(port)
        else:
            from k6_install import open_port
            from k6_live import LiveLink
            from k6_port_lock import serial_lock
            with serial_lock(port,operation='Catalog IQ RX recovery check'), open_port(SimpleNamespace(port=port)) as serial:
                status=LiveLink(serial,timeout=2).status()
        if (not isinstance(status,dict) or not status.get('standby_idle') or
                status.get('transmitting') or status.get('sleeping')):
            raise RuntimeError('Radio is not confirmed awake and idle in RX standby')
        with self._guard:
            if self._job is not job or job['phase'] != 'uncertain':
                raise RuntimeError('IQ capture status changed during recovery check')
            job['phase']='recovered'
            job['message']='Radio responds in RX standby. Earlier capture status remains unverified.'
            return self._public(job)
