#!/usr/bin/env python3
"""Build-only extra isolation for first PA-off second-gain-field diagnostic.

This opt-in overlay replaces the five-code bench policy with exactly
0x22 (known TX reference), 0x12 (measured gain), 0x11 (single candidate). It never affects production firmware, never flashes, and requires the
slower host (full physical preflight + readback on EVERY requested change).
"""
import os
from pathlib import Path

def apply_policy(text: str, replacement: str)->str:
    if text.count('matches!(current, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)')!=1:
        raise ValueError('unexpected predecessor current policy')
    if text.count('matches!(value, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)')!=1:
        raise ValueError('unexpected predecessor requested policy')
    if 'exhaustively_only_five_values' not in text:
        raise ValueError('expected baseline slow research policy not present')
    if 'exhaustive_only_three_register_words' not in replacement:
        raise ValueError('replacement lacks focused tests')
    return replacement

def main():
    flag=os.getenv('K6_SSB_FINE_VREG_NEXT_BENCH','0')
    if flag not in ('0','1'):raise SystemExit('invalid secondary field lab flag')
    if flag=='0':return
    if (os.getenv('K6_SSB_EXCITER_BENCH')!='1'
            or os.getenv('K6_SSB_EXCITER_FAST_BENCH','0')!='0'
            or os.getenv('K6_PA_BIAS_BENCH','0')!='0'
            or os.getenv('K6_LEAN_TXDOG','0')!='1'
            or os.getenv('K6_LIVE_SERIAL','0')!='1'):
        raise SystemExit('Next fine VREG test requires strict slow lab/no fast writes/no PA bias')
    root=Path(__file__).resolve().parent
    policy=root/'build/aura-fd6818b-port/src/app/ssb_exciter_policy.rs'
    original=policy.read_text()
    replacement=(root/'ssb-fine-vreg-next-policy.rs').read_text()
    policy.write_text(apply_policy(original,replacement))

if __name__=='__main__':main()
