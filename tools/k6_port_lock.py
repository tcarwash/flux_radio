"""Portable, process-scoped advisory serial-port lock.

Do not delete lock files: another process may already have opened the inode.
The OS releases the lock when its handle closes, including on process exit.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import json
import time


def port_identity(port, *, windows=None):
    windows = os.name == 'nt' if windows is None else windows
    port = str(port)
    if windows:
        # PySerial accepts COMn and the extended Win32 device spelling.
        if port.startswith('\\\\.\\'):
            port = port[4:]
        if re.fullmatch(r'COM[0-9]+', port, re.IGNORECASE):
            return 'COM' + str(int(port[3:]))
        return port.casefold()
    return os.path.realpath(port)


def _owner_description(handle):
    # Metadata is advisory (older versions may not write it); the OS lock,
    # never this record, is authoritative. Byte zero is locked on Windows.
    try:
        handle.seek(1)
        data = json.loads(handle.read(1024))
        return f" (recorded PID {int(data['pid'])}, operation {data['operation']})"
    except (OSError, ValueError, KeyError, TypeError):
        return " (owner did not publish details)"


@contextmanager
def serial_lock(port, folder=None, *, wait=0.0, operation="serial session"):
    folder = Path(folder) if folder is not None else Path.home() / '.cache' / 'blowfang' / 'pack-ports'
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = hashlib.sha256(port_identity(port).encode()).hexdigest()
    # Open in update mode without truncating an inode another process locks.
    fd = os.open(folder / identity, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'r+b') as handle:
        if os.name == 'nt':
            import msvcrt
            def acquire():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            def release():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            def acquire():
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            def release():
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        deadline = time.monotonic() + max(0, wait)
        while True:
            try:
                acquire()
                break
            except OSError as exc:
                if os.name != 'nt' and not isinstance(exc, BlockingIOError):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    owner = _owner_description(handle)
                    raise BlockingIOError(f'Another operation is using {port}{owner}. '
                                          'Close its session or wait for it to finish; do not delete the lock file.') from exc
                time.sleep(min(0.05, remaining))
        try:
            # Only write after acquiring the lock. Failure to publish metadata
            # must never prevent a valid operation from running.
            try:
                handle.seek(1)
                handle.write(json.dumps({"pid": os.getpid(), "operation": str(operation)[:100]}).encode())
                handle.truncate()
                handle.flush()
            except OSError:
                pass
            yield
        finally:
            try:
                handle.seek(1)
                handle.truncate()
                handle.flush()
            except OSError:
                pass
            release()
