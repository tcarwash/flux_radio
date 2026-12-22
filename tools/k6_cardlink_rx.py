#!/usr/bin/env python3
"""Bounded, receive-only CardLink 16-byte frame decoder and PXK6 reassembler.

Input is a stream of ALREADY DEMODULATED FD6818B 16-byte CardLink frames,
not RTL-SDR I/Q. An RF FSK demodulator is still needed. No K6 API, serial,
SDR device, transmission, RF retry, SPI or Catalog storage is accessed.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import zlib

MAGIC=0xD6
FRAME_BYTES=16
PAYLOAD_BYTES=8
BEGIN,DATA,END,ACK,NAK=1,2,3,4,5
MAX_RECORD_BYTES=2800
MIN_RECORD_BYTES=20
MAX_INPUT_BYTES=16*1024*1024
MAX_COMPLETED=32


@dataclass(frozen=True)
class Frame:
    kind: int
    transfer_id: int
    sequence: int
    payload: bytes

    def __post_init__(self):
        if type(self.kind) is not int or self.kind not in (BEGIN,DATA,END,ACK,NAK):
            raise ValueError("Invalid CardLink frame kind")
        if type(self.transfer_id) is not int or not 0<=self.transfer_id<=65535:
            raise ValueError("Invalid CardLink transfer ID")
        if type(self.sequence) is not int or not 0<=self.sequence<=65535:
            raise ValueError("Invalid CardLink frame sequence")
        if not isinstance(self.payload,bytes) or len(self.payload)!=PAYLOAD_BYTES:
            raise ValueError("CardLink payload is exactly eight bytes")


def crc16(data: bytes) -> int:
    c=0xFFFF
    for octet in data:
        c ^= octet<<8
        for _ in range(8):
            c=((c<<1)^0x1021 if c&0x8000 else c<<1)&0xFFFF
    return c


def _whiten(raw: bytes) -> bytes:
    """DC-balanced XOR whitening on wire bytes 1..15 (matching c/k6/card_air.c)."""
    return raw[:1] + bytes(b ^ (0x55 if i & 1 else 0xAA) for i, b in enumerate(raw[1:], 1))


def encode_frame(frame: Frame) -> bytes:
    body=(bytes([MAGIC,frame.kind]) +
          frame.transfer_id.to_bytes(2,"little") +
          frame.sequence.to_bytes(2,"little") + frame.payload)
    return _whiten(body+crc16(body).to_bytes(2,"little"))


def decode_frame(wire: bytes) -> Frame:
    if len(wire)!=FRAME_BYTES or wire[0]!=MAGIC:
        raise ValueError("Not a CardLink 16-byte frame")
    plain=_whiten(wire)
    if plain[1] not in (BEGIN,DATA,END,ACK,NAK):
        raise ValueError("Not a CardLink 16-byte frame")
    if crc16(plain[:14])!=int.from_bytes(plain[14:16],"little"):
        raise ValueError("CardLink CRC16 mismatch")
    return Frame(plain[1],int.from_bytes(plain[2:4],"little"),
                 int.from_bytes(plain[4:6],"little"),bytes(plain[6:14]))


def _swap_fifo_words(wire: bytes) -> bytes:
    return bytes(b for j in range(0,len(wire),2) for b in (wire[j+1],wire[j]))


def scan_frames(stream: bytes, *, accept_swapped_words: bool=True):
    """Find CRC-qualified fixed frames in noisy/unaligned demod byte output.

    K6 CARD LINK accepts either FD6818B FIFO word byte order. The
    operation is read-only and does not synthesize or claim RF reception.
    """
    if not isinstance(stream,bytes) or len(stream)>MAX_INPUT_BYTES:
        raise ValueError("Demodulated input stream must be at most 16 MiB")
    offset=0
    while offset+FRAME_BYTES<=len(stream):
        window=stream[offset:offset+FRAME_BYTES]
        frame=None
        if window[0]==MAGIC:
            try: frame=decode_frame(window)
            except ValueError: pass
        if frame is None and accept_swapped_words and window[1]==MAGIC:
            try: frame=decode_frame(_swap_fifo_words(window))
            except ValueError: pass
        if frame is not None:
            yield offset,frame
            offset+=FRAME_BYTES
        else:
            offset+=1


def record_meta(payload: bytes) -> tuple[int,int]:
    if len(payload)!=PAYLOAD_BYTES or payload[6:]!=bytes((1,0)):
        raise ValueError("Unknown CardLink record metadata version")
    n=int.from_bytes(payload[:2],"little")
    if not MIN_RECORD_BYTES<=n<=MAX_RECORD_BYTES:
        raise ValueError("CardLink record outside bounded 20..2800 bytes")
    return n,int.from_bytes(payload[2:6],"little")


def make_record_meta(data: bytes) -> bytes:
    if not MIN_RECORD_BYTES<=len(data)<=MAX_RECORD_BYTES:
        raise ValueError("PXK6 record size out of range")
    return len(data).to_bytes(2,"little")+zlib.crc32(data).to_bytes(4,"little")+b"\x01\x00"


def validate_pxk6(data: bytes) -> dict:
    """Match card_record.c PXK6 constraints before accepting an air record."""
    if not isinstance(data,bytes) or not MIN_RECORD_BYTES<=len(data)<=MAX_RECORD_BYTES:
        raise ValueError("Invalid PXK6 record size")
    if data[:4]!=b"PXK6" or data[4]!=1 or data[5]&~1:
        raise ValueError("Invalid PXK6 magic, version, or flags")
    flags=data[5]
    width,height,palette,bits,call_len,grid_len=data[8:14]
    if not 1<=width<=64 or not 1<=height<=64 or (palette,bits) not in (
            (2,1),(8,3),(16,4),(32,5)):
        raise ValueError("Invalid PXK6 dimensions or color depth")
    if call_len>12 or grid_len>8:
        raise ValueError("Invalid PXK6 station metadata")
    payload_size=int.from_bytes(data[14:16],"big")
    raster_bits=width*height*bits
    raster_bytes=(raster_bits+7)//8
    animation_bytes=12 if flags&1 else 0
    expected=call_len+grid_len+palette*3+raster_bytes+animation_bytes
    if payload_size!=expected or len(data)!=16+expected+4:
        raise ValueError("Invalid PXK6 payload size")
    if zlib.crc32(data[:-4])!=int.from_bytes(data[-4:],"big"):
        raise ValueError("PXK6 record CRC32 mismatch")
    if any(v>127 for v in data[16:16+call_len+grid_len]):
        raise ValueError("PXK6 text not 7-bit ASCII")
    start=16+call_len+grid_len
    if any(v>15 for v in data[start:start+palette*3]):
        raise ValueError("Invalid RGB444 palette")
    raster=data[start+palette*3:start+palette*3+raster_bytes]
    bitoffset=0
    for _ in range(width*height):
        idx=0
        for _ in range(bits):
            idx=(idx<<1)|((raster[bitoffset>>3]>>(7-(bitoffset&7)))&1)
            bitoffset+=1
        if idx>=palette:
            raise ValueError("PXK6 raster contains an out-of-range palette index")
    if raster_bits&7 and raster[-1]&((1<<(8-(raster_bits&7)))-1):
        raise ValueError("PXK6 raster padding is nonzero")
    if animation_bytes:
        anim=raster_bytes+start+palette*3
        first=int.from_bytes(data[anim:anim+2],"big")
        ms=int.from_bytes(data[anim+2:anim+4],"big")
        if first==int.from_bytes(data[6:8],"big") or not 100<=ms<=10_000:
            raise ValueError("Invalid PXK6 animation frame reference")
    return {
        "card_id":int.from_bytes(data[6:8],"big"),
        "width":width,"height":height,"palette_colors":palette,
        "callsign":data[16:16+call_len].decode("ascii"),
        "grid":data[16+call_len:16+call_len+grid_len].decode("ascii"),
        "bytes":len(data),
        "crc32":format(zlib.crc32(data),"08x"),
    }


class Receiver:
    """One bounded active reassembly and a bounded set of completed records."""

    def __init__(self):
        self.active_id: int|None=None
        self.length=0
        self.expected_crc=0
        self.expected_seq=0
        self.received=bytearray()
        self.completed: list[tuple[dict,bytes]]=[]
        self.seen:set[tuple[int,int,int]]=set()
        self.duplicates=0
        self.ignored=0
        self.invalid=0

    def push(self,frame:Frame)->tuple[dict,bytes]|None:
        if frame.kind in (ACK,NAK):
            self.ignored+=1
            return None
        if frame.kind==BEGIN:
            if frame.sequence!=0 or frame.transfer_id==0:
                self.invalid+=1
                return None
            try: size,checksum=record_meta(frame.payload)
            except ValueError:
                self.invalid+=1
                return None
            self.active_id=frame.transfer_id
            self.length=size
            self.expected_crc=checksum
            self.expected_seq=1
            self.received=bytearray()
            return None
        if self.active_id!=frame.transfer_id:
            self.ignored+=1
            return None
        if frame.kind==DATA:
            if 0<frame.sequence<self.expected_seq:
                start=(frame.sequence-1)*PAYLOAD_BYTES
                chunk=bytes(self.received[start:start+PAYLOAD_BYTES])
                if chunk and frame.payload[:len(chunk)]==chunk:
                    self.duplicates+=1
                else:
                    self.invalid+=1
                return None
            if frame.sequence!=self.expected_seq or len(self.received)>=self.length:
                self.ignored+=1
                return None
            n=min(PAYLOAD_BYTES,self.length-len(self.received))
            if n<=0 or any(frame.payload[n:]):
                self.invalid+=1
                return None
            self.received.extend(frame.payload[:n])
            self.expected_seq+=1
            return None
        if frame.kind==END:
            if frame.sequence!=self.expected_seq or len(self.received)!=self.length:
                self.ignored+=1
                return None
            try: size,checksum=record_meta(frame.payload)
            except ValueError:
                self.invalid+=1
                return None
            record=bytes(self.received)
            if (size!=self.length or checksum!=self.expected_crc or
                    zlib.crc32(record)!=checksum):
                self.invalid+=1
                return None
            try: info=validate_pxk6(record)
            except ValueError:
                self.invalid+=1
                return None
            fingerprint=(frame.transfer_id,checksum,size)
            self.active_id=None
            self.received=bytearray()
            if fingerprint in self.seen:
                self.duplicates+=1
                return None
            if len(self.completed)>=MAX_COMPLETED:
                self.ignored+=1
                return None
            self.seen.add(fingerprint)
            info={"transfer_id":frame.transfer_id,**info}
            result=(info,record)
            self.completed.append(result)
            return result
        self.invalid+=1
        return None


def decode_stream(data: bytes)->dict:
    receiver=Receiver()
    frames=0
    for _,frame in scan_frames(data):
        frames+=1
        receiver.push(frame)
    return {
        "candidate_crc_valid_frames":frames,
        "completed_cards":[info for info,_ in receiver.completed],
        "duplicates":receiver.duplicates,
        "ignored":receiver.ignored,
        "invalid":receiver.invalid,
        "receiver_mode":"decoded frame bytes only; no RF demodulator",
        "can_transmit":False,
        "has_radio_access":False,
    }


def cli(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demodulated_frames",type=Path,
                        help="byte stream of demodulated 16-byte CardLink frames; NOT SDR IQ")
    parser.add_argument("--out",type=Path,
                        help="only when explicitly requested: save CRC-validated PXK6 records")
    args=parser.parse_args(argv)
    if not args.demodulated_frames.is_file() or args.demodulated_frames.stat().st_size>MAX_INPUT_BYTES:
        parser.error("missing or overlarge demodulated input (16 MiB max)")
    blob=args.demodulated_frames.read_bytes()
    decoder=Receiver()
    for _,frame in scan_frames(blob):
        decoder.push(frame)
    if args.out is not None:
        args.out.mkdir(parents=True,exist_ok=True)
        for info,record in decoder.completed:
            name=f"cardlink-{info['transfer_id']:04x}-{info['crc32']}.pxk6"
            path=args.out/name
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as file:
                file.write(record)
    print(json.dumps({
        "candidate_crc_valid_frames":sum(1 for _ in scan_frames(blob)),
        "cards":[info for info,_ in decoder.completed],
        "duplicates":decoder.duplicates,
        "ignored":decoder.ignored,
        "invalid":decoder.invalid,
        "saved":args.out is not None,
        "mode":"already-demodulated frames only, not SDR IQ; no radio access",
    },indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(cli())
