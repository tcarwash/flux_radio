# TX-15G v2 — test the true disabled `REG70` word

**Frozen before the v2 RF capture.** TX-15G v1 showed that the enabled
zero-gain word `REG70=0x8000` still emits a 1091 Hz FM-deviation component
at about 642 Hz, 27.7% of the gain-60 response. V2 keeps the same RF source,
gain sequence, pilot/holdout split, receiver, fit and thresholds. Its sole
source change is to program `REG70=0x0000` for requested gain zero, disabling
the first-tone source. Nonzero gain words remain `0x8000|(gain<<8)`.

The exact v2 compiled RF code is 900 bytes, SHA256
`a9c45f05378229325942ba448fcddfce04547dc68469a532b7676ed9b5473793`.
The inherited TX-15G v1 protocol records the complete setup and criteria:
[TX-15G v1 protocol](k6-tx15g-tone-gain-protocol-20261123.md). The v1
negative capture remains frozen in
[run 01 report](k6-tx15g-run01-physical-20261123.md).

V2 passes only if the actual off-word response is at most 10% of full-scale
deviation and the same pilot-only timing, repeated-gain consistency,
monotonicity and held-out interpolation limits pass. This test distinguishes
the hardware's enabled zero-gain state from its disabled state; it does not
claim direct RF envelope control.
