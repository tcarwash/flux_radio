#!/usr/bin/env python3
"""Radio Arcade over compiled Cortex-M0 TX/RX and sampled virtual IQ; NO radio.

The FSK transmitter and receiver are *independent compiled fixture modules*:
transmit() preloads the virtual FD6818 native FSK FIFO and emits a timed IQ
waveform; receive() processes it through the virtual RX front end and sampled
FSK detector. Only recovered bytes can reach NimPeer.receive().

This is NOT a K6 installed-modem integration or an on-air game. No hardware,
serial port, SDR device, transmitter/PTT, socket, or live daemon is accessed.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict, replace
import json
from pathlib import Path
import sys
from typing import Iterable

# Run both as a direct script and as `tools.k6_arcade_virtual_rf` from repo root
# despite third-party environments containing another installed `tools` package.
ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    import types
    sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
    # A third-party library also installs a top-level package named `tools`.
    # A direct CLI invocation must resolve this repository's own tools first.
    local_tools = types.ModuleType('tools')
    local_tools.__path__ = [str(ROOT/'tools')]
    sys.modules['tools'] = local_tools

from sim.k6emu.rf.backend import RFBackend
from sim.k6emu.rf.virtual_link import AirSource, Channel, VirtualAir
from tools.k6_fsk_emulator_replay import receive
from tools.k6_fsk_virtual_link import HZ, transmit
from tools.k6_radio_arcade import ArcadeError, Frame, FRAME_SIZE, KIND_ACK, KIND_MOVE, NimPeer

# 35-byte Radio Arcade v1 frame plus one explicit zero byte because the current
# compiled native FIFO fixture uses whole 16-bit words. No CRC/ID stripping is
# permitted. Distinct from the old Groundwave 64-byte over-the-air protocol.
AIR_FRAME_SIZE = FRAME_SIZE + 1
AIR_PAD = b'\x00'
RATE = 240_000


@dataclass(frozen=True)
class Delivery:
    turn: int
    kind: str
    sender: str
    attempt: int
    delivered: bool
    tx_completed: int
    rx_frames: int
    rx_crc_valid: int
    rx_overruns: int
    rx_underflows: int
    reason: str
    virtual_ms: float
    tx_stack_bytes: int
    rx_stack_bytes: int


class VirtualFSKLink:
    """Independent TX and IQ-derived RX with deterministic fault injection.

    Fault tuples: (turn, message-kind, transmission-attempt); e.g. (1,2,1)
    discards the first ACK of turn 1 *after it is generated in the virtual
    channel*. `corrupt` toggles one FSK payload symbol before IQ is sampled.
    Both cases still run the virtual M0 transmitter; no hardware is involved.

    Every call represents one nonoverlapping half-duplex slot. Simultaneous
    same-channel interference is NOT modeled by this driver.
    """
    def __init__(self, channel: Channel = Channel(), *, drops: Iterable[tuple[int,int,int]] = (),
                 corrupt: Iterable[tuple[int,int,int]] = (), rate: int = RATE,
                 tx_hz: int = HZ, rx_hz: int = HZ):
        if type(rate) is not int or not 48_000 <= rate <= 2_000_000:
            raise ValueError('Unsupported virtual SDR sample rate')
        if type(tx_hz) is not int or type(rx_hz) is not int or tx_hz <= 0 or rx_hz <= 0:
            raise ValueError('Invalid virtual RF frequency')
        self.channel = channel
        self.rate = rate
        self.tx_hz = tx_hz
        self.rx_hz = rx_hz
        self.drops = frozenset(drops)
        self.corrupt = frozenset(corrupt)
        for f in self.drops | self.corrupt:
            if (not isinstance(f,tuple) or len(f)!=3 or
                    any(type(v) is not int or v <= 0 for v in f) or
                    f[1] not in (KIND_MOVE,KIND_ACK)):
                raise ValueError('Fault keys must be positive (turn,kind,attempt) tuples')
        self.records: list[Delivery] = []
        self.airtime_ms = 0.0

    def send(self, wire: bytes, *, attempt: int = 1) -> bytes | None:
        """Return only a CRC-valid game frame actually demodulated from IQ."""
        if type(attempt) is not int or attempt <= 0:
            raise ValueError('Invalid virtual transmission attempt')
        packet = Frame.decode(wire)
        fault_key = (packet.turn,packet.kind,attempt)
        kind = 'ACK' if packet.kind == KIND_ACK else 'MOVE'
        # Fresh air and a fresh receiver per half-duplex slot. Only the front
        # end knows the noise and channel error; NimPeer never sees tx bytes.
        air = VirtualAir(replace(self.channel,seed=self.channel.seed+len(self.records)))
        tx = transmit(air,[wire+AIR_PAD],rate=self.rate,tune=self.tx_hz,gap_us=12_000)
        if tx['completed']!=1 or tx['aborted'] or tx['rejected'] or tx['overflows']:
            raise RuntimeError(f'Virtual M0 TX fixture did not complete safely: {tx}')
        # Disturb one *symbol after preamble/sync*, before IQ sampling. The RX
        # remains free to acquire this frame, but the application's CRC must
        # detect the damaged message. This is not post-decoder corruption.
        if fault_key in self.corrupt:
            symbol=(20+32)*8  # action byte, after 16-byte preamble + 4-byte sync
            air.bursts[0].bits[symbol]*=-1
        duration=air.bursts[-1].end+.080
        self.airtime_ms+=duration*1000
        rx_backend=RFBackend(AirSource(air,self.rate,self.rx_hz))
        try:
            frames,rx=receive(rx_backend,tune=self.rx_hz,duration=duration,
                              frame_bytes=AIR_FRAME_SIZE,threshold=4,poll_us=1000)
        finally:
            rx_backend.close()
        valid=[]
        for raw in frames:
            if len(raw)!=AIR_FRAME_SIZE or raw[-1:]!=AIR_PAD:
                continue
            try:
                Frame.decode(raw[:-1])
            except ArcadeError:
                continue
            valid.append(raw[:-1])
        dropped = fault_key in self.drops
        # Fail closed on ambiguous or multiple frames. Do not leak arbitrary
        # receiver bytes to the game, even if the modem falsely acquired sync.
        received = valid[0] if len(valid)==1 and not dropped else None
        if dropped:
            reason='scheduled virtual receiver erasure'
        elif len(valid)>1:
            reason='ambiguous multi-frame acquisition'
        elif not frames:
            reason='no FSK frame acquired'
        elif not valid:
            reason='invalid frame/CRC/pad'
        else:
            reason='ok'
        self.records.append(Delivery(packet.turn,kind,packet.sender,attempt,received is not None,
                                     tx['completed'],len(frames),len(valid),
                                     rx['fsk']['overruns'],rx['fsk']['underflows'],reason,
                                     round(duration*1000,3),tx['stack_bytes'],rx['stack_bytes']))
        return received


def play_game(channel: Channel = Channel(), *, moves: Iterable[int] = (3,2,3,2,2),
              drops: Iterable[tuple[int,int,int]] = (),
              corrupt: Iterable[tuple[int,int,int]] = (), max_attempts: int = 3,
              session: int = 0xA7C0DE01) -> dict:
    """Run two local virtual peers using *only* waveform-demodulated messages.

    One peer is the current sender, the other receives and returns an ACK.
    The sender retries the exact same pending packet after lost data/ACK.
    No new turns start while its prior turn lacks a valid acknowledgement.
    """
    if type(max_attempts) is not int or not 1 <= max_attempts <= 8:
        raise ValueError('max_attempts must be 1..8')
    link=VirtualFSKLink(channel,drops=drops,corrupt=corrupt)
    first=NimPeer('AG7SU','K7ABC',session,'AG7SU')
    second=NimPeer('K7ABC','AG7SU',session,'AG7SU')
    choices=tuple(moves)
    if not choices or len(choices)>12 or any(type(x) is not int or not 1<=x<=3 for x in choices):
        raise ValueError('Only 1..12 valid Nim selections are supported')
    for take in choices:
        if first.winner:
            raise ArcadeError('Move script continues after game over')
        sender,recipient=(first,second) if first.next_station==first.local else (second,first)
        pending=sender.move(take)
        for attempt in range(1,max_attempts+1):
            data=link.send(pending,attempt=attempt)
            if data is not None:
                reply=recipient.receive(data)
                if reply is not None:
                    ack=link.send(reply,attempt=attempt)
                    if ack is not None:
                        sender.receive(ack)
            if sender.pending() is None:
                break
        if sender.pending() is not None:
            raise ArcadeError(f'Virtual RF ACK timeout at turn {sender.turn} after {max_attempts} attempts')
        if first.snapshot()!=second.snapshot():
            raise ArcadeError('Virtual peers disagree after acknowledged turn')
    return dict(mode='compiled M0 virtual IQ; NO REAL RF',
                winner=first.winner,turns=first.turn,stones=first.stones,
                delivered=sum(r.delivered for r in link.records),
                attempted=len(link.records),airtime_ms=round(link.airtime_ms,3),
                clean=all(r.reason=='ok' for r in link.records),
                records=[asdict(r) for r in link.records])


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cn-db',type=float,default=25,help='virtual C/N in a 25 kHz band')
    p.add_argument('--offset-hz',type=float,default=0,help='synthetic RX frequency offset')
    p.add_argument('--clock-ppm',type=float,default=0,help='virtual sender baud-rate drift')
    p.add_argument('--seed',type=int,default=1)
    p.add_argument('--drop-first-ack',action='store_true',help='erase virtual ACK of turn 1 once')
    p.add_argument('--corrupt-first-move',action='store_true',help='flip one RF symbol in turn 1 once')
    args=p.parse_args()
    channel=Channel(cn_db=args.cn_db,offset_hz=args.offset_hz,
                    clock_ppm=args.clock_ppm,seed=args.seed)
    # When both faults are requested, the first MOVE has no ACK at all;
    # inject the ACK erasure on the subsequent successfully received attempt.
    first_ack_attempt = 2 if args.corrupt_first_move else 1
    out=play_game(channel,
                  drops={(1,KIND_ACK,first_ack_attempt)} if args.drop_first_ack else (),
                  corrupt={(1,KIND_MOVE,1)} if args.corrupt_first_move else ())
    print(json.dumps(out,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
