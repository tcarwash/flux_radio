"""Read-only RTL-SDR USB enumeration for Flux Catalog device selection.

Explicit user action only. This does not open a tuner, change its frequency,
start samples, create transmit streams, or claim exclusivity. A discovered
receiver may still be busy in Sotto Monitor or another SDR application.
"""
from __future__ import annotations

import ctypes as C


def enumerate_receivers(*, library=None) -> list[dict]:
    """Return bounded USB receiver descriptions from librtlsdr's count APIs.

    The native `rtlsdr_get_device_count/name/usb_strings` calls enumerate USB
    metadata. No `rtlsdr_open` or direct device handle is ever created.
    """
    if library is None:
        try:
            library = C.CDLL('librtlsdr.so.0')
        except OSError as exc:
            raise RuntimeError('librtlsdr is not installed on the Catalog host') from exc
    try:
        count = library.rtlsdr_get_device_count
        name = library.rtlsdr_get_device_name
    except AttributeError as exc:
        raise RuntimeError('The installed librtlsdr lacks device enumeration') from exc
    count.argtypes = []
    count.restype = C.c_uint32
    name.argtypes = [C.c_uint32]
    name.restype = C.c_char_p
    n = int(count())
    if not 0 <= n <= 32:
        raise RuntimeError('Unexpected RTL-SDR device count')
    strings = getattr(library,'rtlsdr_get_device_usb_strings',None)
    if strings is not None:
        strings.argtypes = [C.c_uint32,C.c_void_p,C.c_void_p,C.c_void_p]
        strings.restype = C.c_int
    discovered = []
    for index in range(n):
        raw = name(index)
        label = raw.decode('utf-8','replace')[:100] if raw else 'RTL-SDR USB receiver'
        item = {'index':index,'name':label,'manufacturer':'','product':'','serial':''}
        if strings is not None:
            vendor,product,serial = [C.create_string_buffer(256) for _ in range(3)]
            if strings(index,vendor,product,serial)==0:
                item.update(manufacturer=vendor.value.decode('utf-8','replace')[:100],
                            product=product.value.decode('utf-8','replace')[:100],
                            serial=serial.value.decode('utf-8','replace')[:100])
        discovered.append(item)
    return discovered
