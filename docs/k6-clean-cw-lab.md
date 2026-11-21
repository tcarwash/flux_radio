# Clean CW research (experimental, not qualified)

Opt in with K6_CLEAN_CW=1, K6_EL_POWER=1, K6_LEAN_TXDOG=1.
True CW disables TX tone, subaudio and microphone ADC, leaves PLL enabled
between elements, and waits 15 ms before first PA enable. CWF is unchanged.
There is no local sidetone while transmitting. Envelope shaping is not yet implemented.

Legacy cable command 0x7c, address 0: LE32 frequency (433500000 only),
WPM (12–30), uppercase Morse text (1–24 bytes, <=6 s). Signed LE32 reply:
nonnegative APC target; negative refusal. No retries. Address 1 with empty
payload gives TX inhibit, physical PTT, watchdog ready, band lock. Address 2
gives five LE32 words: watchdog init stage, boot CFGR1, vector check bits,
current CFGR1, remap feature. These diagnostics do not transmit.

Hardware checkpoint: SPI backup (2 MiB) saved locally; initial clean CW image,
automated sender and diagnostic images flashed and cable session accessible.
Initial automated request refused (-1); SDR capture contained no confirmed TX.
Subsequent read-only diagnostics showed watchdog_ready=0, TX inhibit/PTT=0.
Initial stage 0, current CFGR1=2, feature enabled. After fixing the boot App
stack overlay's self-matching guard, stage/readback became corrupt-looking
(0xc0c0c000/0xc0c0, boot CFGR1 0xc0000000). Suspect stack/static corruption;
not yet proven. Do not key until watchdog state and actual timeout behavior
are independently verified. No RF purity claim or live CWID qualification.

No physical SPI backups, key material or raw SDR captures in git.

## Hardware results: 2026-11-20

The K6_RAM0=stack layout relocates App, RX ring, and screen, keeps the original
11776-byte arena, and reserves 6312 bytes for the main stack in the proof build.
The physical radio reported watchdog stage 4, vector checks 0x307, boot/current
mapping 2. Live serial 0x63 returns readiness without entering the loader.
The explicit RF-off watchdog proof (0x64) verified PA=0x0022 and TX-state off,
then armed a 100 ms deadline; the reboot note was (2,5767,100). Timer wrap
granularity permits up to about 6.55 seconds of lateness. This is a recovery
backstop, not a precision transmit timer.

Bench command 0x7c address 3 adds a profile byte after WPM: 0=capped EL
(min(derived EL,76)), 1=original EL, 2=factory Low. Address 0 uses profile 0.
All use the existing lock, TX inhibit, PTT checks, valid factory calibration,
and watchdog. Never retry a TX request. The host requires explicit --confirm-tx
and uses a port lock. Do not select factory Low without a rated load, coupling,
and attenuation appropriate for that power. No absolute output power measured.

Same 433.500 MHz, AG7SU at 20 WPM, RTL center 433.750 MHz, 1.024 MS/s, gain 0:
APC 78: 16 elements, median held-dash 10th-to-90th power ratio 27.2 dB,
94.5 Hz ripple, strongest adjacent sidebands about -3.4 dBc.
APC 76: 16 elements, ratio 27.3 dB, ripple 89.8-90.6 Hz, sidebands about -3 dBc.
APC 180 (factory Low): 16 elements, ratio 0.2 dB, +/-94.5 Hz windows typically
around -48 dBc (worst observed -45.8 dBc). No endpoint clipping in any capture.
All captures local only, under serial-test-output/clean-cw. Analyzer script
reports held-dash and timing metrics. The threshold-based pulse durations are
biased by envelope shape and noise; do not interpret them as calibrated WPM.
The apparent carrier frequency was ~433.46955 MHz, not calibrated against a
frequency standard. Do not attribute this absolute offset to the transmitter
alone. No wideband harmonic or absolute power measurement.

Conclusion: strong evidence of a power-dependent amplitude instability.
Earlier FSK captures also exhibited it at intermediate APC settings; exact
knee varies with conditions/mode. Factory Low is the qualified bench baseline
for CLOSE-IN carrier stability only. Low APC 76 is not a reliable stable CW
profile despite the name stable-el; do not assume capped EL fixes native CW.
Next: measure keyed edge envelope at factory Low, test shaping without dwelling
in the unstable intermediate APC region, then test VHF and power/temperature
dependence. Keep tests bench-only; no production default changes yet.

## Stepped envelope and precise Morse timing

Physical radio, 433.500 MHz, factory Low APC 180, AG7SU at 20 WPM. The
reference capture has median 10–90% amplitude rise 4.03 ms and 90–10% fall
8.28 ms, but an abrupt initial amplitude step. Profiles 3 and 4 step the APC
through 1/5 to 5/5 of the calibrated target, then reverse the steps and turn
the PA off; explicit waits are 500 us between steps, plus register-write
time. No dwell in the unstable intermediate range. Profile 4 delays the
falling ramp by 9 ms relative to profile 3, compensating for RF crossings.
Element and gap scheduling use the independent 100 us uptime counter.
Profile 4 is the preferred experimental CW bench profile, NOT a production
default. The automatic sender now observes physical PTT and power-off during
both marks and gaps and refuses to TX when busy-lock is enabled (the legacy
cable session cannot guarantee a valid RX busy indication). No retries.

| Metric | Factory Low, original | Stepped 3 | Stepped 4 |
|---|---:|---:|---:|
| Median 10–90% rise (ms) | 4.03 | 4.08 | 4.18 |
| Median 90–10% fall (ms) | 8.28 | 6.17 | 6.28 |
| Integrated 250–500 Hz dBc | -30.53 | -33.24 | -33.57 |
| Integrated 500–1000 Hz dBc | -34.01 | -39.82 | -40.11 |
| Integrated 1000–2000 Hz dBc | -36.96 | -42.43 | -42.85 |
| Integrated 2000–5000 Hz dBc | -37.54 | -38.51 | -39.03 |

These are receiver-relative integrated spectral bands normalized to energy
inside +/-250 Hz, not calibrated emission-mask or harmonic measurements.
All three captures contain 16 Morse elements with no ADC endpoint clipping.
Profile 4: dots typically 58.5–60.8 ms (first 55.0 ms); dashes 178.8–181.0 ms;
intra-element gaps 59.4–60.1 ms; inter-letter gaps 181.8–182.4 ms.
Measured at half power using 51.2 kS/s baseband and ~0.5 ms smoothing.
The remaining initial shortening and absolute frequency error need study.

Health telemetry: live 0x65 read-only reply, three signed LE32 values
(temp ADC sum, VREF ADC sum, battery centivolts). Requires idle awake RX.
CLI: tools/k6_live.py --port PORT health. Legacy cable 0x68 now restores
SysTick after sampling; the capture script logs pre/post health. Profile 4
temperature/reference ratio 1.241378 -> 1.242073, battery 686 cV both times.
This tiny change is not a calibrated temperature measurement or PA thermal
qualification. Live health and standby status verified on physical hardware.
The raw captures and per-element JSON are local under serial-test-output/clean-cw.

Repeat the edge analysis with:
    python3 tools/k6_clean_cw_edges.py PATH.npy
    python3 tools/k6_clean_cw_analyze.py PATH.npy

Next: verify first-element timing, VHF/temperature/unit dependence, local-only
sidetone and nonblocking CWID scheduler before enabling on normal operation.

## Independent MCU sidetone

Profile 5 is the same factory-Low shaped and timing-corrected RF path as
profile 4, plus a separate 700 Hz, 1/16 duty TIM1_CH4 square wave on PA11.
This is the voice-pager speaker input, not the RFIC tone generator. No DMA
or shared arena use. Refuses an active TIM1/DMA user; saves/restores timer
configuration and PA11 fields, mutes the speaker before release. RX entry
and RF-off close the sidetone. Manual true CW uses this independent audio
while transmitting, but still uses the legacy unshaped PA edges. First
manual key has an additional 30 ms audio-settling delay; manual timing and
audible speaker level remain unverified. CWF and practice audio unchanged.

Hardware profile 5 on the same 433.500 MHz fixture: 16/16 elements, ADC
endpoint clipping zero, median rise 4.07 ms, fall 6.06 ms, typical dots
60 ms and dashes 180 ms. Held-dash integrated sideband windows (stronger
side of each +/- harmonic, +/-35 Hz, relative to +/-50 Hz carrier):
profile 4 median at 700/1400/2100/2800 Hz = -52.8/-59.8/-60.6/-61.3 dBc;
profile 5 = -53.3/-61.4/-60.7/-61.1 dBc. Integrated keyed spectrum at
500–1000 Hz -40.03 dBc versus -40.11 dBc without local tone. No measurable
degradation in this close-in comparison; audible tone needs operator
confirmation. Health ratio 1.242252 -> 1.241888, 690 cV both times.
Watchdog stage 4/readback 0x307, normal live standby after transmission.
This does not qualify wideband emissions, manual CW timing or VHF.
Before VHF emission confirm the antenna/load and receiver fixture suit 2 m.
Build retains 6260 bytes stack and 11776 bytes arena. Raw captures local only.

## Paused for live serial and Hamlib development (2026-11-20)

Checkpoint b3cf087 is the tested sidetone build. Preserve this worktree
and local RF captures; no further RF tests until the serial project releases
the shared bench. Resume with first-element/manual timing and audible sidetone
confirmation, then VHF with a suitable load/coupling fixture, then async CWID.
Factory Low shaped profile 5 is the UHF reference, not a production setting.
Keep the expanded-stack layout and verified independent TX watchdog; do not
enable remote TX or assume the intermediate APC region is stable.


## Manual key-up RF cutoff safety candidate (2026-11-20)

The operator reported that an on-air carrier continues after releasing the
physical CW key on the experimental sidetone image. **Do not repeat RF testing
on the previous image.** Code inspection found that `cw_carrier_off` only
writes `REG_PA=0x0022`; the RFIC remains in TX state until the BK-IN hang
expires (nominally 120 ms in Full or 800 ms in Semi). Prior bench work also
observed strong RF pickup with the PA nominally off, so PA register shutdown
alone is not evidence that radiation has stopped. This is a plausible cause,
not yet an independently measured diagnosis of the operator's transmission.

On isolated branch `fix/cw-keyup-rf-cut`, the clean-CW image now services a
physical key release **ahead of the UI-mode guard**, immediately disables the
PA and local sidetone, calls `enter_rx` to put the RFIC in idle/RX state and
clear TX band pins, then clears key, TX, and hang state. This intentionally
disables CW and CWF hang across elements in the experimental image. The radio
will reinitialize TX between elements, so first-element timing and fast-keying
performance are not qualified. CWF still turns off its RFIC tone generator.

Only offline tests and the compiled-firmware emulator may be used without an
operator at a suitably monitored dummy-load bench. Before any new transmission,
verify that key-up immediately clears RF on an independent receiver or RF
monitor, and that power-off always cuts RF. Keep the rollback image available.
**No hardware / RF qualification has yet occurred for this fix.**


## Low-power key-up SDR measurement (2026-11-20)

User clarified severe audible pitch drift/sawtooth occurred on **Medium** on
both stepped-envelope and unshaped safety firmware; do not attribute the
severe oscillation to the step patch based on that comparison. The independent
RTL-SDR Low-power sample was sent with this unshaped key-up safety firmware
(`aad3207`) at 146.560 MHz. Raw capture and full analysis are outside git:
`/home/tyler/flux-bench/cw-rx-146560-20261120/analysis.md`.

Detected 39 keying elements; median 10–90% rise **5.25 ms** and median
90–10% fall **0.765 ms** with no persistent RF carrier between elements.
The fall is much shorter than the erroneous early estimate of 6.5 ms (edge
indexing error). A fast fall relative to rise is a credible click source.
Long-mark frequency varies by only a few Hz in the combined SDR/transmitter
measurement; the ~10.3 kHz absolute offset is attributable at least in part
to the previously observed RTL-SDR ~70 ppm clock error. Keep Medium-power
RF/APC stability as a separate investigation with a suitable dummy load.

## Low-power, VHF-only falling envelope candidate (2026-11-20)

The latest *received* IQ capture (Low, 146.560 MHz, on unshaped key-up safety
firmware `aad3207`) shows 39 elements with median 10-90% RF rise 5.25 ms,
but median 90-10% fall 0.765 ms. This asymmetric hard falling edge is a
plausible cause of key clicks, but the receiver's AGC/audio response remains a
possible contributor. Original `.cu8`, metadata and PNG edge overlays:
`/home/tyler/flux-bench/cw-rx-146560-20261120/analysis.md`.

Branch `experiment/cw-low-fallshape` (forked from safety commit `07b19ea`)
tries **only shaping the falling edge**. It leaves the original first-key
settling, key-down and 5.25 ms natural RF rise unchanged. On physical key-up,
only if modulation is native CW, TX frequency is precisely 146.560 MHz, and
selected power is factory `Low`, it changes the FD6818B calibrated APC target
through 4/5, 3/5, 2/5, 1/5, with nominal 1000 us interstep delays, before
writing PA-off and *unconditionally* entering RX. Any Medium/High/ExtraLow or
other frequency takes the original immediate hard PA-off/RX path. Physical
power-off aborts the ramp and the final PA-off/RX still happens. Maximum
post-release intentional ramp delay is about 4 ms plus SPI writes; it never
uses the 120/800 ms BK-IN hang. CWF remains on the old path.

**Experimental and not RF qualified.** This is *not* yet a verified fix:
intermediate APC settings were unstable at some power/frequency combinations
and the Medium-power oscillation reproduced in the unshaped firmware. Even at
Low, amplitude vs APC setting is nonlinear and may have transient spectral
components. Do not deploy or flash automatically. Bench validation must use a
rated dummy load, attenuated independent SDR, identical low-power fixture,
standby watchdog proof, and immediate RX/TX-inhibit verification. Compare
frequency, amplitude monotonicity and 90-10% fall shape, clicks and spectral
splatter against the unshaped saved capture. Roll back immediately for drift,
sawtooth, or carrier that persists after key-up.

A second limitation is that the first sidetone/TX setup can add ~45 ms before
key-down transmission; that latency is deliberately unmodified. If we later
want a production CW envelope, validate across the legal TX bands and power
calibration tables rather than treating this single frequency as qualified.


## Falling-envelope candidate field failure (2026-11-20)

**UNQUALIFIED / DO NOT REFLASH** the candidate at `ce50782`. The operator
reported the trial was 'real bad'; independent receive-only RTL-SDR IQ at
146.560 MHz captured three long marks with large within-mark instantaneous
frequency variation (~150–195 Hz standard deviation across 10 ms samples)
compared with ~1–3 Hz in the previous unshaped Low sample. The measured
falling edge widened modestly (~1.59 ms median instead of ~0.765 ms), far
from the intended 4–5 ms clean envelope. Severe instability during the
held marks dominates this result.

**Important uncontrolled variable:** the fall-ramp code is strictly gated
to power setting Low; the live status protocol does NOT report the selected
power. A prior apparently identical oscillation was traced to Medium power,
and the selected power was not independently verified for the new capture.
We cannot definitively say this ramp was active or caused the instability.
No further transmission should be made with the trial image until power
telemetry and controls are improved.

Rollback to the previous image completed 96/96 KB; live status verified
standby, transmitter off, PTT released and watchdog stage 4 ready. The raw
IQ, metadata and quantitative report are stored outside git at:
`/home/tyler/flux-bench/cw-rx-146560-low-fallshape-20261120/analysis.md`.
Future trials must verify the selected power and actual PA target read-only
before comparing envelope behavior.
