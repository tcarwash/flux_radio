# TX16N run 02 — pilot word was not restored before payload

**Physical capture:** November 23, 2026 PST. TX16N v2 was frozen in
`1931398` before this single conducted 433.500 MHz transmission. The result
is **unqualified**.

The module completed the 40-bit routine and returned 40. The original
trusted signed slot-30 executable was restored and readback verified; both
VFOs returned to 144.390 MHz RX and TX was off. The SDR capture lasted
5.12 s and measured PA duration was 1.4526875 s. Raw IQ SHA256:
`b22deb7440e85ffbdfbf8af1220fe7ed195c4bff7766d701d19240ec199bf9c3`.

The DCS023 pilot passed (correlation 0.7552), but controls measured only
43.80 Hz separation, and the fixed held-out decoder recovered 23/40 bits.
The preamble fit found 2.6 ms, below the frozen 2.8 ms accepted range, so
the message was not qualified.

Source review after the capture found that the module wrote the DCS023 pilot
word to REG08 and never restored the all-one raw DCS word before the controls
and payload. The hardware therefore continued transmitting the pilot's
codeword. This invalidates the intended static all-one source assumption and
explains why extending the controls did not recover the TX16M-like two-level
means. TX16N v3 restores REG08 to 0x7FFFFF immediately after the pilot, then
runs the same controls, timing, and payload; its source hash and protocol are
frozen separately before another RF attempt.

The full transaction receipt, capture, and unchanged v2 score are archived
outside Git as `tx16n-muse-run02.json`, `tx16n-muse-run02.npy`, and
`tx16n-muse-run02-score-v1.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
