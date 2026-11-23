# TX16N v5 — resolve preamble phase with the measured FM polarity

**Protocol frozen before v5 RF.** TX16N run 04 remains a v4 negative under
its original scorer. An exploratory, post-capture diagnostic using the
polarity already measured from the independent controls placed its preamble
one symbol later and decoded `SLOW!` 40/40. That exploratory reanalysis is
not counted as a qualification; v5 requires new independent RF captures.

## Receiver correction

The known preamble alternates `1,0`. V4's phase search assumed bit 1 had
positive discriminator sign, although the long controls measured bit 1 as
negative (normal polarity) and bit 0 as positive (inverted polarity). The
alternating pattern made a one-symbol phase shift produce a high positive
correlation. V5 multiplies the known preamble signs by the sign of the
one-minus-zero control level difference before the same bounded phase and
period search. It does not use payload symbols, change any threshold, or
alter the RF module.

The exact 1101-byte RF-enabled module remains unchanged at SHA256
`4f05fe22c96b427b71cf2bf8c261245ec9678721eba702467a308f2aeaec6822`.
The payload remains `SLOW!` at 4790 us, with the same all-one REG08 source,
240 ms controls, 24-symbol preamble, and 1800 ms lease. Only the receiver's
polarity-aware preamble phase fit differs from v4.

## Fixed acceptance

Control means and their midpoint still use only the four 240 ms controls.
Preamble phase and period still use only the known alternating preamble,
within a 4.4–5.8 ms / ±12 ms search. Held-out payload decisions remain fixed
center-window means and cannot tune the decoder. Acceptance remains PA
duration ≥0.70 s, pilot correlation ≥0.48, polarity separation ≥500 Hz,
control repeat spread ≤20%, preamble correlation ≥0.55, fitted period
4.8–5.4 ms, and exactly 40/40 bits. Two new, independent v5 captures must
pass these same rules for a positive research claim. Any failure stays
unqualified.
