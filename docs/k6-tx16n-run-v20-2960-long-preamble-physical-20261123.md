# TX16N v20 — 2960 μs with 48-symbol preamble, two physical captures

The exact source, compiled image, finer preamble-only scorer and acceptance
criteria were frozen in `354bdfa`. Both runs used a 1232-byte module with
code SHA-256 `3f81667204d6c904861b6e5e79fa44f3a0c10710824be854473f4185f7cb696c`.
Before each run, the shared serial lock was available, the expected firmware
was live, TX was idle and both VFOs were at 144.390 MHz. Firmware returned 64
for each conducted dummy-load transmission; original module and VFO state
were restored after each.

| Run | IQ SHA-256 | PA duration | Fitted period / preamble corr. | Pilot corr. | REG51 separation | Payload |
|---|---|---:|---|---:|---:|---|
| 01 | `a8486f1335a0730b8f97ef28947f0f7aa1a5366ebfec25a09a1705637b591231` | 1.6205 s | 3.180 ms / 0.999873 | 0.7576 | 1222.2 Hz | `N0CALL73`, 64/64 |
| 02 | `05970075ce5a32d7176b059303ee78e12d3761e44d8a669b00b4cd548f11cb47` | 1.6202 s | 3.175 ms / 0.999877 | 0.7797 | 1222.5 Hz | 61/64, 3 errors (`N0C.L.?3`) |

Both passed pilot, control, timing, carrier and restoration gates, but the pair
did not pass the exact payload-repeatability criterion. At the same 2960 μs
request, a longer preamble and 5 μs timing grid improved on the previous
coarse 3.200 ms fit; one run decoded perfectly and the other missed three
bits. This is encouraging but does not qualify the setting. The 2970 μs
request remains the fastest source request with two exact 64/64 results.
These remain conducted binary-FM results, not repeater survival, spectrum
compliance or arbitrary complex IQ.
