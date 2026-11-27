# Opt-in Sotto 1200 RAM micro-build for K6

This is an **offline, isolated research branch**, not a firmware release:
`research/k6-codec-micro-20261126`, checked out at
`/storage5/dev/flux-k6-codec-micro-20261126`. The pinned Sotto
submodule stays at upstream `598f1bc` with no file changes.

## What `--ram-micro` changes

`tools/k6_sotto_module.py` already builds a generated, temporary
Sotto encoder source for K6-specific context/stack reuse. The new
optional `--ram-micro` flag applies four additional exact, bounded
transformations **only to that temporary source**:

1. Reduces the low-pass/pitch `x4` history from 240 to 222 samples
   (36 bytes less state; minimum required capacity is 221).
2. Removes the 80-word `a` analysis/scores array (160 bytes).
3. Reuses the dead low FFT bins for harmonic levels during the envelope
   analysis (upstream's harmonic scan has already consumed those bins).
4. Reuses 150 bytes of the unused 204-byte tail of the FFT buffer for
   lag-search scores. A compile-time assertion checks disjointness.

The original Flux compact DCT and coder/analysis scratch union remain
in place. The library's other modes and its SPI codebook header are
unchanged. This option does NOT reduce RF device servicing, remove
yield points, change VFO control or operate the transmitter.

## Verified offline build

| Resource | Default | `--ram-micro` |
|---|---:|---:|
| GP0 TX module size | 9,784 B | 9,764 B |
| Encoder state | 3,148 B | **2,952 B** |
| Scratch available from 14,976-byte arena | 4,128 B | 4,148 B |
| Conservative scratch requirement | 4,080 B | 3,884 B |
| Conservative headroom | 48 B | **264 B** |

The generated module's bytes were **identical** to a separately built
control module using the experimental Sotto source from local commit
`1ca77d3`: SHA-256
`bcf5a376264da62da2c625221237a83efbb53d63e8e95ee838e4c0e86f34d117`.
This makes the source-generation change independently reproducible
without dirtying or changing the pinned submodule.

The Sotto research branch also passed three 6-second speech golden
comparisons (450 total 40ms superframes), nine deterministic
3-second waveforms (675 superframes), an address-sanitized encoding
run, and Cortex-M0 cycle-model tests. All 1,125 relevant superframes
from the exact-RAM builds were identical to unmodified Sotto 1200.
The modeled standalone encoder time was 24.13 MHz baseline and
23.93 MHz with both RAM changes.

## Reproduce

```sh
cd /storage5/dev/flux-k6-codec-micro-20261126
python3 tools/test_sotto_ram_micro.py

# Build only, DO NOT flash or run:
python3 tools/k6_sotto_module.py \
  --host-resources --gp0-irq-tx --ram-micro \
  --out /tmp/k6-sotto-micro-qualification
```

Use a new `--out` directory each time; the command refuses to
overwrite. The generated `manifest.json` includes
`ram_micro=true`, `scratch_required=3884`, and the calculated
headroom. Omit `--ram-micro` for the unchanged baseline.

**Next release gate:** validate real GP0 microphone queue, FFT timing,
FSK packet preload, IRQ ownership, decoder yields and FSK foreground
scheduling under this exact module. The memory saving is proven,
but it does not itself fix the existing live `GP0 ENGINE` abort.
No hardware flash/transmission or merge to main has occurred.
