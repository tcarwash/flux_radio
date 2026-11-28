"""Proposed K6 on-radio memory groups: offline SPI object and menu simulator.

Neither a deployed firmware ABI nor an assigned KUL2 object ID. Maintains
existing 32-byte channel records byte-for-byte. The extra SPI object is
versioned and checks each slot's raw record fingerprint before use.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import struct
import zlib

MAGIC = b'K6CG'
VERSION = 1
SLOTS = 1000
CHANNEL_BYTES = 32
MAX_GROUPS = 32
MAX_NAME = 12
HEAD = struct.Struct('<4sBBHI')
ENTRY = struct.Struct('<HBI')
NAME_RE = re.compile(r'^[A-Z0-9][A-Z0-9 _.\-]{0,11}$')


def validate_name(value: str) -> str:
    if not isinstance(value, str) or not NAME_RE.fullmatch(value):
        raise ValueError('group name must be 1–12 uppercase printable ASCII characters')
    return value


def fingerprint(record: bytes) -> int:
    if not isinstance(record,bytes) or len(record) != CHANNEL_BYTES:
        raise ValueError('raw channel record must contain 32 bytes')
    return zlib.crc32(record) & 0xffffffff


def occupied(record: bytes) -> bool:
    if len(record) != CHANNEL_BYTES:
        raise ValueError('invalid channel size')
    return record != b'\xff' * CHANNEL_BYTES and record[:4] != b'\xff' * 4


@dataclass(frozen=True)
class Membership:
    slot: int
    group_id: int
    crc32: int


@dataclass(frozen=True)
class Directory:
    groups: tuple[str, ...]
    members: tuple[Membership, ...]

    def __post_init__(self):
        if not isinstance(self.groups,tuple) or len(self.groups) > MAX_GROUPS:
            raise ValueError('invalid groups count')
        if not isinstance(self.members,tuple) or len(self.members) > SLOTS:
            raise ValueError('invalid membership count')
        for name in self.groups:validate_name(name)
        if len(set(self.groups)) != len(self.groups):
            raise ValueError('duplicate group name')
        slots = set()
        for m in self.members:
            if (type(m.slot) is not int or not 0 <= m.slot < SLOTS
                    or type(m.group_id) is not int or not 1 <= m.group_id <= len(self.groups)
                    or type(m.crc32) is not int or not 0 <= m.crc32 <= 0xffffffff):
                raise ValueError('invalid group membership')
            if m.slot in slots:
                raise ValueError('duplicate slot assignment')
            slots.add(m.slot)

    def encode(self) -> bytes:
        body = bytearray()
        for name in self.groups:
            encoded = name.encode('ascii')
            body.extend((len(encoded),))
            body.extend(encoded)
        for m in sorted(self.members, key=lambda x:x.slot):
            body.extend(ENTRY.pack(m.slot,m.group_id,m.crc32))
        return HEAD.pack(MAGIC,VERSION,len(self.groups),len(self.members),
                         zlib.crc32(body)) + body

    @classmethod
    def decode(cls, blob: bytes) -> 'Directory':
        if not isinstance(blob,bytes) or len(blob) < HEAD.size or len(blob) > 16384:
            raise ValueError('invalid memory group object size')
        magic,version,ng,nm,crc = HEAD.unpack_from(blob)
        if magic != MAGIC or version != VERSION or ng > MAX_GROUPS or nm > SLOTS:
            raise ValueError('unknown memory group directory format')
        data = blob[HEAD.size:]
        if zlib.crc32(data) != crc:
            raise ValueError('memory group directory CRC mismatch')
        cursor = 0
        names=[]
        for _ in range(ng):
            if cursor >= len(data):
                raise ValueError('truncated memory group names')
            count = data[cursor]
            cursor += 1
            if not 1 <= count <= MAX_NAME or cursor+count > len(data):
                raise ValueError('invalid memory group name length')
            try:name = data[cursor:cursor+count].decode('ascii')
            except UnicodeError as exc:raise ValueError('non-ASCII group name') from exc
            names.append(validate_name(name))
            cursor += count
        if cursor + nm * ENTRY.size != len(data):
            raise ValueError('invalid memory group entry length')
        members=[]
        for offset in range(cursor,len(data),ENTRY.size):
            slot,group,crc32 = ENTRY.unpack_from(data,offset)
            members.append(Membership(slot,group,crc32))
        return cls(tuple(names),tuple(members))

    @classmethod
    def from_bank(cls, bank: bytes, labels: dict[int,str]) -> 'Directory':
        validate_bank(bank)
        if not isinstance(labels,dict):
            raise ValueError('labels must map slots to group names')
        names=[]
        members=[]
        for slot,label in sorted(labels.items()):
            if type(slot) is not int or not 0 <= slot < SLOTS:
                raise ValueError('invalid channel slot')
            record=bank[slot*CHANNEL_BYTES:(slot+1)*CHANNEL_BYTES]
            if not occupied(record):
                raise ValueError('cannot assign an empty channel')
            name=validate_name(label)
            if name not in names:
                if len(names) >= MAX_GROUPS:raise ValueError('too many groups')
                names.append(name)
            members.append(Membership(slot,names.index(name)+1,fingerprint(record)))
        return cls(tuple(names),tuple(members))

    def apply(self, bank: bytes) -> tuple[dict[int,str], tuple[int,...]]:
        """Return valid slot labels and stale assignments (fail closed)."""
        validate_bank(bank)
        labels={}
        stale=[]
        for member in self.members:
            record = bank[member.slot*CHANNEL_BYTES:(member.slot+1)*CHANNEL_BYTES]
            if not occupied(record) or fingerprint(record) != member.crc32:
                stale.append(member.slot)
            else:
                labels[member.slot] = self.groups[member.group_id-1]
        return labels,tuple(stale)


def validate_bank(bank: bytes):
    if not isinstance(bank, bytes) or len(bank) != SLOTS * CHANNEL_BYTES:
        raise ValueError('expected exactly 1000 raw 32-byte channels')


class Navigator:
    """Reference K6 memory list/scan-group selection; no RF or PTT control."""
    def __init__(self, bank:bytes, directory: Directory | None=None):
        validate_bank(bank)
        self.bank = bank
        self.directory = directory
        self.labels,self.stale = directory.apply(bank) if directory else ({},())
        self.selected_group = None
        self.selected_slot = None
        self.scan_started = False

    def choose(self, name: str | None):
        if name is not None and (not self.directory or name not in self.directory.groups):
            raise ValueError('unknown memory category')
        self.selected_group=name
        self.selected_slot=None
        self.scan_started=False

    def visible(self) -> tuple[int,...]:
        candidates=[]
        for slot in range(SLOTS):
            record=self.bank[slot*CHANNEL_BYTES:(slot+1)*CHANNEL_BYTES]
            if occupied(record) and (self.selected_group is None
                                    or self.labels.get(slot)==self.selected_group):
                candidates.append(slot)
        return tuple(candidates)

    def next(self, direction: int = 1) -> int | None:
        if direction not in (-1,1):raise ValueError('direction must be -1 or +1')
        visible=self.visible()
        if not visible:
            self.selected_slot=None
            return None
        if self.selected_slot not in visible:
            self.selected_slot=visible[0 if direction==1 else -1]
        else:
            index=visible.index(self.selected_slot)
            self.selected_slot=visible[(index+direction)%len(visible)]
        return self.selected_slot

    def scan(self, *, skip=lambda slot,record: False) -> tuple[int,...]:
        # This reference does not assign scan timing, squelch or RF ownership.
        return tuple(slot for slot in self.visible() if
                     not skip(slot,self.bank[slot*CHANNEL_BYTES:(slot+1)*CHANNEL_BYTES]))
