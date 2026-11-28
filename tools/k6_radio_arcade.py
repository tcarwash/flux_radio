"""Portable, transport-neutral Flux Radio Arcade v1 turn-message prototype.

This is an OFFLINE fixture, not a K6 module or a path to RF. It never accesses
serial, SDR, SPI or PTT. Packets are *data to be carried* by a separately
qualified and authorized bidirectional packet modem, not commands to transmit.

The first reference game is 12-stone Nim (take 1-3 stones, last wins). Future
arcade games can share the same bounded frame header without inheriting Nim.
"""
from __future__ import annotations

from dataclasses import dataclass
import binascii
import re
import struct
import zlib
from typing import Iterable

MAGIC = b"FA"
VERSION = 1
GAME_NIM = 1
KIND_MOVE = 1
KIND_ACK = 2
HEADER = struct.Struct("<2sBBBBIH8s8sIB")
FRAME_SIZE = HEADER.size + 2
MAX_FRAME = 64
CALL = re.compile(r"^(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{3,8}$")
assert FRAME_SIZE <= MAX_FRAME


class ArcadeError(ValueError):
    """Unrecognized/invalid/stale game input; never an RF instruction."""


def _callsign(value: str) -> str:
    if not isinstance(value, str) or not CALL.fullmatch(value):
        raise ArcadeError("Use a 3-8 character uppercase alphanumeric station ID with letters and digits")
    return value


def _wire_call(value: str) -> bytes:
    return _callsign(value).encode("ascii").ljust(8, b"\0")


def _read_call(value: bytes) -> str:
    prefix, separator, padding = value.partition(b"\0")
    if separator and any(padding):
        raise ArcadeError("Malformed station ID padding")
    try:
        station = prefix.decode("ascii")
    except UnicodeError as exc:
        raise ArcadeError("Station ID must be ASCII") from exc
    if _wire_call(station) != value:
        raise ArcadeError("Malformed station ID")
    return station


@dataclass(frozen=True)
class Frame:
    kind: int
    session: int
    turn: int
    sender: str
    receiver: str
    state_tag: int
    action: int
    game: int = GAME_NIM

    def encode(self) -> bytes:
        if self.kind not in (KIND_MOVE, KIND_ACK) or self.game != GAME_NIM:
            raise ArcadeError("Unsupported game or message kind")
        if type(self.session) is not int or not 0 < self.session <= 0xFFFFFFFF:
            raise ArcadeError("Invalid game session")
        if type(self.turn) is not int or not 1 <= self.turn <= 0xFFFF:
            raise ArcadeError("Invalid turn number")
        if type(self.state_tag) is not int or not 0 <= self.state_tag <= 0xFFFFFFFF:
            raise ArcadeError("Invalid game state tag")
        if type(self.action) is not int or not 1 <= self.action <= 3:
            raise ArcadeError("Invalid Nim action")
        if self.sender == self.receiver:
            raise ArcadeError("Game must have distinct participants")
        header = HEADER.pack(MAGIC, VERSION, self.game, self.kind, 0,
                             self.session, self.turn, _wire_call(self.sender),
                             _wire_call(self.receiver), self.state_tag, self.action)
        return header + struct.pack('<H',binascii.crc_hqx(header,0xFFFF))

    @classmethod
    def decode(cls, blob: bytes) -> 'Frame':
        if not isinstance(blob, bytes) or len(blob) != FRAME_SIZE:
            raise ArcadeError("Invalid arcade frame length")
        if struct.unpack_from('<H',blob,HEADER.size)[0] != binascii.crc_hqx(blob[:-2],0xFFFF):
            raise ArcadeError("Arcade frame CRC mismatch")
        magic,version,game,kind,flags,session,turn,src,dst,tag,action = HEADER.unpack_from(blob)
        if magic != MAGIC or version != VERSION or flags:
            raise ArcadeError("Unknown arcade protocol or reserved flags")
        if game != GAME_NIM or kind not in (KIND_MOVE,KIND_ACK):
            raise ArcadeError("Unsupported arcade game or frame kind")
        frame = cls(kind,session,turn,_read_call(src),_read_call(dst),tag,action,game)
        if frame.encode() != blob:
            raise ArcadeError("Noncanonical arcade frame")
        return frame


def choose_packet_provider(providers: Iterable[dict], *, preferred: str | None = None) -> dict:
    """Select only a reported, independently qualified RX+TX packet service.

    Selecting a modem is NOT permission to key PTT. No current live K6 packet
    RX provider is established by this helper; the caller must pass evidence.
    """
    if preferred is not None and (not isinstance(preferred,str) or not preferred):
        raise ArcadeError("Invalid requested modem name")
    for p in providers:
        if not isinstance(p,dict) or not isinstance(p.get('name'),str) or not p['name']:
            continue
        if preferred is not None and p['name'] != preferred:
            continue
        if p.get('family') not in ('native_fsk','kiss_packet'):
            continue  # not a packet modem; e.g. Sotto voice is NOT eligible
        if (p.get('rx_packets') is not True or p.get('tx_packets') is not True or
                p.get('verified') is not True or type(p.get('max_payload')) is not int or
                p['max_payload'] < FRAME_SIZE or p.get('ready') is not True):
            continue
        return dict(name=p['name'],family=p['family'],max_payload=p['max_payload'])
    raise ArcadeError("No verified bidirectional packet provider supports Radio Arcade")


@dataclass(frozen=True)
class Snapshot:
    stones: int
    turn: int
    next_station: str | None
    winner: str | None
    waiting_for_ack: bool


class NimPeer:
    """One participant in a fixed, prearranged two-station virtual game.

    Packet I/O is external and must be provided by a safe, explicit modem
    workflow. Pending moves are retransmitted byte-for-byte, never recreated
    with a new turn number. State tags are CRC32 consistency checks, NOT
    authentication and NOT anti-spoofing security.
    """
    def __init__(self, local: str, remote: str, session: int, starter: str):
        self.local = _callsign(local)
        self.remote = _callsign(remote)
        if self.local == self.remote or starter not in (self.local,self.remote):
            raise ArcadeError("Participants and starter must match")
        if type(session) is not int or not 0 < session <= 0xFFFFFFFF:
            raise ArcadeError("Invalid session ID")
        self.session=session
        self.starter=starter
        self.stones=12
        self.turn=0
        self.next_station=starter
        self.winner=None
        self._pending: bytes | None = None
        self._last_received: bytes | None = None
        self._last_reply: bytes | None = None

    def snapshot(self) -> Snapshot:
        return Snapshot(self.stones,self.turn,self.next_station,self.winner,self._pending is not None)

    def _tag(self) -> int:
        # Both radios must use the same canonical order, independent of local.
        other=self.remote if self.starter == self.local else self.local
        payload=(b'FluxArcade/Nim1' + struct.pack('<IHH',self.session,self.turn,self.stones)
                 + _wire_call(self.starter)+_wire_call(other)
                 + _wire_call(self.next_station or self.winner))
        return zlib.crc32(payload) & 0xFFFFFFFF

    def _apply(self, station: str, take: int):
        if station != self.next_station or self.winner or not 1 <= take <= min(3,self.stones):
            raise ArcadeError("Out-of-turn or illegal Nim move")
        self.stones -= take
        self.turn += 1
        if self.stones == 0:
            self.winner=station
            self.next_station=None
        else:
            self.next_station=self.remote if station == self.local else self.local

    def move(self,take: int) -> bytes:
        if self._pending is not None:
            raise ArcadeError("Previous move not acknowledged; resend pending frame")
        if type(take) is not int or not 1 <= take <= 3:
            raise ArcadeError("Nim move must take 1, 2 or 3 stones")
        if self.next_station != self.local or self.winner:
            raise ArcadeError("It is not this station's turn")
        wire=Frame(KIND_MOVE,self.session,self.turn+1,self.local,self.remote,self._tag(),take).encode()
        self._apply(self.local,take)
        self._pending=wire
        return wire

    def pending(self) -> bytes | None:
        return self._pending

    def receive(self,blob: bytes) -> bytes | None:
        frame=Frame.decode(blob)
        if (frame.session != self.session or frame.sender != self.remote or
                frame.receiver != self.local):
            raise ArcadeError("Wrong session or directed station IDs")
        if frame.kind == KIND_ACK:
            if self._pending is None:
                return None  # duplicate/delayed ACK never changes state
            prior=Frame.decode(self._pending)
            if (frame.turn != prior.turn or frame.action != prior.action or
                    frame.state_tag != self._tag()):
                raise ArcadeError("ACK does not match the pending turn/state")
            self._pending=None
            return None
        if self._last_received == blob:
            return self._last_reply  # identical duplicate: ACK, do NOT replay move
        if (frame.turn != self.turn+1 or frame.state_tag != self._tag() or
                self.next_station != self.remote or self.winner):
            raise ArcadeError("Stale, conflicting or out-of-turn remote move")
        self._apply(self.remote,frame.action)
        # A valid subsequent move from the opponent implicitly confirms our
        # previous move even if our ACK was lost on the return channel.
        self._pending=None
        ack=Frame(KIND_ACK,self.session,self.turn,self.local,self.remote,
                  self._tag(),frame.action).encode()
        self._last_received=blob
        self._last_reply=ack
        return ack
