#!/usr/bin/env python3
"""Offline two-peer Radio Arcade example; NO RF, modem, UART or radio access.

Usage: python3 tools/k6_radio_arcade_demo.py
"""
from __future__ import annotations

from k6_radio_arcade import Frame, NimPeer


def main():
    left=NimPeer('AG7SU','K7ABC',0x1A2B3C4D,'AG7SU')
    right=NimPeer('K7ABC','AG7SU',0x1A2B3C4D,'AG7SU')
    moves=(3,2,3,2,2)
    print('OFFLINE VIRTUAL ARCADE — no packets transmitted over radio')
    for take in moves:
        sender=left if left.snapshot().next_station=='AG7SU' else right
        receiver=right if sender is left else left
        wire=sender.move(take)
        ack=receiver.receive(wire)
        if sender.snapshot().turn==1:
            # Demo a dropped ACK and a byte-identical retransmission.
            ack2=receiver.receive(sender.pending())
            assert ack==ack2
            print('  [first ACK dropped; repeated frame safely acknowledged]')
        sender.receive(ack)
        assert left.snapshot()==right.snapshot()
        print(f'  {Frame.decode(wire).sender} took {take}; {sender.snapshot().stones} remain')
    assert left.snapshot().winner=='AG7SU'
    print(f'Winner: {left.snapshot().winner} · {left.snapshot().turn} turns · 35-byte wire frames')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
