# TX16N v21 — 2965 μs with a 48-symbol preamble, two physical captures

The source, exact image, fine-grid preamble-only scorer, and acceptance
criteria were committed as `0926cee` before either capture. The shared serial
lock and radio idle/firmware/VFO state were checked before each run. Both
transmissions were conducted through the confirmed dummy-load bench; each
returned firmware result 64 and restored the original slot 30 code and both
VFOs to 144.390 MHz.

The exact 1232-byte module code SHA-256 is
`b7307d827e98f817b78d6d16c5a9a1497a5928172204e4b1ac94ebe35fd3aed9`.

| Run | IQ SHA-256 | PA duration | Fitted period / preamble corr. | Pilot corr. | REG51 separation | Payload |
|---|---|---:|---|---:|---:|---|
| 01 | `b81f57b27a4a4baedce434d7255211fc77dcbe72aa7e9f97362311a4fc9c133f` | 1.6203 s | 3.185 ms / 0.999935 | 0.7648 | 1222.0 Hz | `N0CALL73`, 64/64 |
| 02 | `b42dab94d6d1fcb980a62594abc597a89772768cc197630ef0605ca6f14f8363` | 1.6210 s | 3.185 ms / 0.999894 | 0.7845 | 1222.2 Hz | `N0CALL73`, 64/64 |

Control repeat spreads were 0.75% and 0.72%. Both captures pass the frozen
64-bit held-out criteria. With the same 48-symbol preamble and 5 μs clock
grid, this is the fastest 64-bit setting so far with two exact passes. The
2960 μs request produced one pass and one 61/64 result, so this result
supports 2965 μs but does not qualify 2960 μs. It remains conducted binary
FM; no repeater path, spectrum compliance, or arbitrary complex-IQ result is
claimed.
