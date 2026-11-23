# Flux K6 FD6818B — exhaustive TX waveform / modulation vector ledger

**Created:** November 22, 2026 (Pacific; many RF archive stamps UTC 2026-11-23).
**Scope:** UV-K6-derived Flux/BK4829 B-chip firmware, serial module API and physical PCB.
**Objective:** distinguish all credible hardware paths to *useful digital
modulation* from the much harder goal of **independently programmable
arbitrary complex RF I/Q**.

This is a living research register, not proof that every candidate
has been attempted. Every candidate is defined by its B-chip
entry point, actual observations, next falsifiable experiment,
risk, and the remaining limitation. Negative results are retained.
The physical “validated” state always means *the exact experiment
observed*, never a claim that nearby modes also work.

## Verification standard / evidence classes

- **P: Physical transmitted RF captured**, unchanged accepted source,
  independently scored with raw U8 SDR IQ and predeclared criteria.
- **S: Strong source/document evidence**, correct B-driver register
  semantics but not adequate live RF test.
- **E: Cortex-M0 emulator plus synthetic receiver**, no live RF proof.
- **N: Physical negative/inconclusive**, cannot promote to success
  on register readback or emitted energy alone.
- **H: Hardware or routing hypothesis**, needs PCB pad/connector
  verification, hardware modification or dedicated source clock.
- **X: External alternative**, more capable but not the existing
  unmodified K6 RFIC.

Every new physical experiment should include: exact source hash,
chip ID / build check, original module and VFO status, hard TX
lease, dummy-load condition, baseline SDR occupancy/overload,
a frozen predeclared positive/negative test, raw RF IQ digest,
FW run result, signed module backup, and readback restoration.
No silent automatic retry, no unlocked on-air TX or blind SPI
erasure. More destructive firmware/SPI work requires a tested
boot-recovery pathway and a full dump before modification.

## Independent modulation vectors and the state of evidence

| ID | Proposed RF actuator | Evidence | Proven or limited capability | Next *separate* falsifiable physical test |
|---|---|---|---|---|
| TX-01 | Native analog voice MICIN ADC and FM modulator | S/E | Stock voice transmission; Flux API26 MICIN-enable is compiled. Physical isolated external source on shared serial/mic interface NOT verified | Reversible external MICIN pad/source, audio waveform + RF comparison, then test wide/deemphasis bypass |
| TX-02 | GPIO/PWM microcontroller synthesized audio fed MICIN | H | PA11 currently feeds speaker DAC path, not proven MICIN loopback | Board test points, dual-ground safety, external isolated resistor/DAC and conducted RF |
| TX-03 | Internal REG_70/71 audio-tone 1 | P | 502–2519 Hz real FM audio tones, 150/s updates, 144 heldout IDs, source-predicted RF phase | TX-15V oscillator reset/freeze/gain gating; demanded phase state and dual-tone |
| TX-04 | REG_70/72 second oscillator / DTMF dual tone | S | B driver describes dual-tone/DTMF mode, but REG72 also used as native FSK baud and not validated live together | Separate muted native-FSK state, static dual-tone and simultaneous changing words, spectral compare |
| TX-05 | REG_70 dynamic gain and output gate | **P** | Parallel TX15V live RF: oscillator **continues phase during gated OFF** (0.246°/0.022° recovered audio-phase error); TX15W: seven gain codes 8–80 give **848–4070 Hz** recovered deviation at 1091Hz; TX15G v3: two prospective ~40/s captures pass; v5: two fresh ~50/s captures pass with 1.51%/0.50% disabled residual and 1.15%/0.48% heldout RMSE; v6: two ~97/s captures fail the frozen linear transfer limits (pilot r 0.844/0.887, disabled leakage 32.5%/27.9%, max holdout error 49.5%/43.8%) | Build a measured REG70 transition-response model before retrying 100/s; keep FM-deviation separate from RF carrier AM |
| TX-06 | REG_51/07 primary CTCSS FM oscillator | **P** | **Two live TX16A trials**: 67/100/151.4/203.5 Hz retune while one TX remains keyed, all five tones correct | TX-16B subaudio-gain ladder, TX-16D phase continuity and phase selection |
| TX-07 | REG_07 tail CTCSS oscillator bank (separate 0x2000) | S | Stock 55Hz tail generation, bank routing; not independently dynamic TX-signed phase | Change bank while primary CTCSS transmits, measure actual phase and interaction |
| TX-08 | REG_08 raw 23bit serializer, selectable binary-FM 0/1 levels, REG_51 polarity | **P** | **TX16H** global clock 48ms words; **TX16J** RADIO 40/40 twice @50bps; **TX16K** 240/240 chosen bits across 100/143/200bps; **TX16L** SPEED 40/40 @250bps, but K6MOD 9 errors/40 @333 and PIXEL 16/40 @500; **TX16N** single-write REG51 polarity: guarded 310bps EAGER 40/40 twice, N0CALL 48/48 twice, and N0CALL73 64/64 twice at fitted 3.25ms. 2915us trials failed (v15 59/64 twice; v16 near-payload-marker 47/64 and 58/64). 2970us request passed 64/64 twice. 2945us failed 49/64 and 48/64; 2960us with 24-symbol preamble failed 60/64 and 59/64. With a 48-symbol preamble/fine clock fit, 2960us yielded one pass and one 61/64; 2962us yielded one pass and one 62/64; 2965us passed 64/64 twice at 3.185ms. Still FM, not carrier IQ. | Try a neighboring faster setting only with independent training and a preregistered receiver; repeater path remains separate |
| TX-09 | REG_51 CTCSS modulation gain [6:0] | **P** | **Two TX16B physical recordings:** gain 0 OFF, 8–64 produce 224–719Hz FM deviation at constant 100Hz tone and keyed RF PA; repeat gain32 ~0.04% | Model gain/noise bandwidth, very fast per-symbol ramps, phase/frequency interaction |
| TX-10 | REG_70/71 + REG_51/07 simultaneous two-source FM | **P** | **Two TX16C physical RF runs**, high 1100Hz and low 100Hz on same RF, joint deviation within ~0.1% of solo for tested gains | Broader gain/deviation/phase/sum-bandwidth matrix, extreme tone separation |
| TX-11 | Native REG_59/5F/72 binary FIFO FSK | P | Direct 4800bps binary chips; 300-symbol/s 8-FSK *information* from binary PDM, bit recovery; high ~107–171% archived complex IQ heldout EVM | Training-only phase-response model, direct 2FSK spectral/deviation and pilot-free payload |
| TX-12 | B-chip undocumented native 4FSK/DMR transmit mode | S/N | DMR/4FSK code in available B path is **RX** DSP, not demonstrated 4-level *TX* FIFO | Trace actual TX hardware selectors in B vendor source, single-shot 4-level chip decoding if discovered |
| TX-13 | REG_38/39 center-frequency PLL low-word writes | **N** | **Two TX17C physical captures**: readback changes ±50/100 words but RF carrier moves only ~±5 Hz while keyed; no immediate synthesizer DAC | TX-17D explicit RXON/TXON relatch with stable external clock and safety gating |
| TX-14 | REG_3B/3C crystal offset/PLL reference trim | S/N | Older non-B static trim; no independently verified fast B-chip signed FM entry point | B-chip-only readback and low-power TX reference comparison with hard trim restore, then PLL phase settling |
| TX-15 | REG_40 FM deviation scaling | S | Static deviation setting exists, dynamic gain and interaction not fully validated on B | Fixed tone plus timed REG40 gain ladder, check clipping, restore and spectral load |
| TX-16 | REG_2B TX HPF/pre-emphasis/LPF bypass | S | Original FD6818 differences; B-chip configs exist but physical transfer not mapped | Isolated mic or RFIC tone generator sweeps with each filter/bypass flag, TX/RX attribution |
| TX-17 | TX PA on/off gating (CW) | P | True CW keyed RF PA, bounded tail/attack; not a smooth amplitude phase DAC | PA transient spectral and phase-reset reference, low power conducted |
| TX-18 | PA APC power/envelope word (polar AM part) | P/N | Measured hysteresis 70–80%, 48Hz high-side contrast ~95%, near91Hz ~40% retention; no reliable wideband envelope | Static linearization and independent, physically joint APC + FM source measured complex IQ |
| TX-19 | REG_70/71 FM + APC simultaneous complex polar | E/N | Offline counterfactual fusion only, **no jointly transmitted polar RF proof**; prior remote safety gate blocked joint FSK/APC test | Single constrained safe joint capture with independent program clock and RF IQ EVM + spectrum |
| TX-20 | TCXO/ref-input analog modulation, two-point FM | H | Unmapped B-chip oscillator pad and bias; risk to crystal PLL lock | PCB test-point/oscillator-power audit, isolated reversible tiny perturbation, protect spectrum |
| TX-21 | I2S/MCBSP serial PCM into B-chip TX | S/H | Old non-B REG_04/75/76 may be **RX output only**; one GP0-to-MCU PB1 net, cannot assume TX ingress | B-specific transceiver direction map and digitally sampled TX RF trial after GPIO/I/O isolation |
| TX-22 | Internal compander/VOX/DTMF/SELCALL and scrambling | S | Source controls voice level/data detection, possible alternative FM sources; most functions used as RX DSP not TX arbitrary waveforms | B-only source trace of TX hardware gain/scrambler and standalone modulated conducted test |
| TX-23 | External DAC/audio module into MICIN or IF | X/H | Likely physically realizable with add-on and board access, frees baseband waveform choice; serial/mic jack clash needs alternate pads | Reversible daughterboard and calibrated IQ/spectral verification |
| TX-24 | External I/Q downconverter, transverter, SDR gateway | X | Only clear conventional route to guaranteed arbitrary IQ if internal chip limits remain | Design 50-ohm low-power IF/IQ test point, filter, mixer, PA gating and regulatory compliance |

## Chronological strong evidence (source of truth)

- **TX-15S** [three recordings, source-generated FM and actual received complex-RF phase prediction](k6-tx15s-distributed-pilot-carrier-physical-20261122.md). Predictive coherence ~0.72–0.94 depending run; it is **source-constrained FM**, not general RF I/Q.
- **TX-15T/U** [independent commanded retained phase displacement](k6-tx15u-independent-phase-steering-physical-20261122.md). Four fresh model-frozen prospective checks: **two A controls and two B pulses** pass; B03 predicted +93.8°, observed +90.1°; B04 +69.3° predicted, +74.5° observed. Initial TX15T control failed and remains documented.
- **TX-15G v3** [fixed-tone REG70 gain vector](k6-tx15g-run04-05-physical-20261123.md). Two new prospective conducted RF captures pass the pilot-edge-fit scorer. A fixed 1091-Hz oscillator is shaped through 48 gain events; disabled-word residual is 2.48%/2.55% of full scale, gain60 is 2421/2414 Hz FM deviation, and the 32 held-out events are predicted at 1.97%/2.06% normalized RMSE. This is an audio-FM deviation envelope, not direct RF PA amplitude/IQ.
- **TX-15G v4 run06** [first 50/s capture](k6-tx15g-run06-physical-20261123.md). Firmware completed the full vector and the radio/module restored cleanly. The analyzer returned non-qualification because of a 6% repeated-pilot-fit gate omitted from the frozen protocol. This remains a failure/diagnostic; two new trials will use v5's protocol-aligned scorer.
- **TX-15G v5 runs 07–08** [two prospective 50/s captures](k6-tx15g-run07-08-physical-20261123.md). Both independent captures pass the corrected frozen scorer: fitted updates 20.255/20.305 ms, disabled residual 1.51%/0.50%, heldout NRMSE 1.15%/0.48%, and max error 3.72%/1.10%. This remains audio-FM deviation shaping, not direct RF envelope/IQ.
- **TX-15G v6 runs 09–10** [two 100/s limit-study captures](k6-tx15g-run09-10-physical-20261123.md). Both complete and restore cleanly, but the frozen pilot/holdout scorer rejects their response. This does not prove a hardware rate ceiling; a measured transition model is needed before another fast-rate claim.
- **TX16N v12** [310 bit/s EAGER with a trailing stop symbol](k6-tx16n-run16-17-physical-20261123.md). Two independent fresh captures recovered 40/40 held-out bits, following two v10 no-guard captures that missed only the final bit. Preamble fit was 3.250 ms and final-bit margin exceeded 715 Hz in both. This is a repeatable short FM payload result; next test another message and a longer payload.
- **TX16N v13** [48-bit N0CALL payload](k6-tx16n-run18-19-physical-20261123.md). Two independent 310 bit/s captures recovered all 48 held-out bits, with 3.250 ms preamble fit and final-bit margins above 535 Hz. The same REG51 one-write-per-symbol source and stop guard work for a longer six-character message.
- **TX16N v14** [64-bit N0CALL73 payload](k6-tx16n-run20-21-physical-20261123.md). Two independent 310 bit/s captures recovered 64/64 held-out bits. The 1.549 s PA interval stayed within the 1.8 s watchdog lease; control and preamble criteria passed in both captures.
- **TX16N v15/v16** [320-bit/s near-payload marker study](k6-tx16n-run-v16-320-sync-physical-20261123.md). Two v15 captures recovered 59/64 each; v16 added a fixed 16-symbol timing marker and recovered 47/64 and 58/64. Module and frequency restoration passed each time, but the preregistered exact 64/64 gate failed. The faster setting is not qualified.
- **TX16N v17** [intermediate-rate 64-bit payload](k6-tx16n-run-v17-315-physical-20261123.md). Two independent captures at a 2970 μs request (fitted 3.200 ms) passed 64/64 `N0CALL73`; pilot, controls, preamble, firmware completion and restoration all passed. This brackets the tested long-payload threshold against the failing 2915 μs trials. It remains conducted FM, not repeater or arbitrary-IQ evidence.
- **TX16N v18** [2945 μs boundary trial](k6-tx16n-run-v18-3155-physical-20261123.md). Two independent captures both fitted 3.150 ms and decoded only 49/64 and 48/64 bits; firmware completion and restoration passed. The 2970 μs request remains the fastest demonstrated setting that passed this exact 64-bit payload twice.
- **TX16N v19** [2960 μs midpoint trial](k6-tx16n-run-v19-316-physical-20261123.md). Both captures fitted 3.200 ms, but decoded 60/64 and 59/64 bits with repeated errors at indices 31, 33, 41 and 52. Thus a 3.200 ms fitted preamble period alone does not guarantee transfer; the 2970 μs request remains the fastest qualified source setting.
- **TX16N v20** [48-symbol preamble timing trial](k6-tx16n-run-v20-2960-long-preamble-physical-20261123.md). At the same 2960 μs request, finer preamble-only timing fit resolved 3.180/3.175 ms; one capture passed 64/64 and the other recovered 61/64. The setting remains unqualified pending a repeatable pair.
- **TX16N v21** [2965 μs long-preamble trial](k6-tx16n-run-v21-2965-long-preamble-physical-20261123.md). Two independent captures recovered the full 64-bit `N0CALL73` payload, both with a 3.185 ms fine-grid preamble fit. This is the fastest setting passing twice so far; 2960 μs remains mixed.
- **TX16N v22** [2962 μs long-preamble trial](k6-tx16n-run-v22-2962-long-preamble-physical-20261123.md). One capture was 64/64 and the other 62/64, both with a 3.180 ms fit. It remains unqualified; 2965 μs is still the fastest repeatable point.
- **TX16N v23** [2964 μs long-preamble trial](k6-tx16n-run-v23-2964-long-preamble-physical-20261123.md). Two captures recovered 61/64 and 62/64 with the same 3.180 ms fitted period; recurring payload errors at indices 24 and 52 leave this point unqualified. 2965 μs remains the fastest repeatable exact payload. This is binary FM only.
- **TX16M** [single-register DCS polarity waveform bandwidth](k6-tx16m-polsrc-physical-20261123.md). Two independent captures verify stable opposite deviation and alternating FM through a 2.5-ms requested dwell (about 2.71 ms RF-implied). The 1.25-ms stage is exploratory/attenuated. This is a spectral toggle test, not chosen-payload BER; the next discriminator is new held-out payload data or a different modulation actuator.
- **TX-16A** [live dynamically retuned CTCSS carrier](k6-tx16a-subaudio-physical-20261122.md). Two real RF recordings; exact correct 100/67/151.8/100/203.5Hz on air, REG07-only retune.
- **TX-16C** [simultaneous audio + subaudio FM](k6-tx16c-two-generator-physical-20261122.md). Two real RF recordings; both 1100 and 100Hz coexist while keyed with joint/solo FM deviation ~0.999–1.001.
- **TX-16B** [dynamic subaudio modulation gain](k6-tx16b-gain-physical-20261122.md). Two independently captured conducted RF runs with monotonic subaudio gain ladder and stable repeated gain32; gain64 ≈719 Hz recovered FM deviation at constant 100 Hz.
- **TX-16D** [CTCSS phase gating inconclusive](k6-tx16d-ctcss-phase-physical-20261122.md). Two real captures with extremely repeatable relative phases (≤0.05° cross-run) but free-run/freeze/reset models ALL fail locked ≤30° criterion; requires new phase/transition model, not a fabricated pass.
- **TX-16E v2** [live DCS codeword and polarity](k6-tx16e-dcs-physical-20261122.md). Two separate actual 134.4bps DCS RF recordings: 3/3 heldout 023/025/inverted states decoded in each. Before v2, a PA-off diagnostic established REG07/08 readback zero despite successful writes.
- **TX-16F** [non-Golay raw 23-bit source injection](k6-tx16f-raw23-physical-20261122.md). Two real RF recordings, both 3/3 heldout raw A/B/RAW A inverted recovered with strong codeword margins; source precommitted `f0d9a2d` before RF.
- **TX-16G** [dynamic raw 23-bit word-update timing](k6-tx16g-physical-20261122.md). Two real guarded RF captures, both 2/2 at 220ms and 4/4 at 105ms, but **48ms only 1/4** with per-window phase fitting, NOT qualified under original test; partial-frame RF word identity demonstrated.
- **TX-16H** [prospective globally phase-locked 48ms source words](k6-tx16h-physical-20261123.md). Two RF captures, new non-Golay words, **8/8** short states best-identified and **7/8** margin-qualified each; global 134.4bps source clock strongly beats reset/frame-latch. 30ms exploratory 2/4.
- **TX-16I** [physical binary FM level positive but literal FLUX! bit decode negative](k6-tx16i-physical-20261123.md). REG08 raw 0x0/0x7fffff levels separate by 1223Hz; 14/40 original bit errors due ~0.605ms per-word register overhead, preserved negative result.
- **TX-16J** [prospective literal ASCII RADIO over REG08 RF](k6-tx16j-physical-20261123.md). Two independent fresh conducted RF captures **40/40 bits** exact each at **50 payload bits/s**, using source scheduler compensated for measured register write overhead. Trained receiver only on non-payload controls; original trusted radio slot/VFO restored.
- **TX-15V/TX-15W** concurrent main worktree physical reports: `/storage5/dev/flux-native-fsk-pdm/docs/k6-tx15v-gate-phase-physical-20261122.md` (REG70 output gating keeps tone oscillator free-running), and `/storage5/dev/flux-native-fsk-pdm/docs/k6-tx15w-gain-physical-20261122.md` (REG70 85-ms gain ladder keeps recovered audio phase and provides monotonic frequency-deviation levels). Both are *FM/audio* observations, not general RF carrier IQ DAC.
- **TX-17C** separate main worktree physical report:
  `/storage5/dev/flux-native-fsk-pdm/docs/k6-tx17c-direct-synth-physical-20261122.md` (two negative RF trials; parallel work not modified). Low word readback != frequency DAC.
- **TX-20/TX-21** [APC-envelope evidence](k6-apc-fine-hysteresis-bandwidth.md) and [untransmitted polar composite](k6-polar-combined-iq-offline-20261122.md) — cannot claim simultaneous arbitrary RF-IQ.

## Next experiment order

1. **FSK-09S-A/B** B-chip-specific FIFO/status source audit and status-only headroom observation; never read destructive REG5F or refill without a qualified headroom signal.
2. **TX-17D** carrier-synth forced relatch, first as a bounded single retune with settle/phase-loss measurement; no symbol-rate claim unless RF-on continuity and PLL settling are observed.
3. **TX-16D2/TX-16I** CTCSS gate-phase model and arbitrary chosen low-rate patterns, keeping source timing and receiver training separate.
4. **TX-20/21** jointly transmitted APC plus selected FM after single-actuator phase, envelope and spectrum measurement.
5. **TX-11/TX-18/TX-23/24** native multilevel TX-source and external digital-baseband/MICIN/IQ routes, requiring B-specific direction maps and recoverable wiring.

## Implementation and remote-work conventions

Current tested TX-16 research worktree:
`/storage5/dev/flux-tx16-subaudio-modulation`,
branch `research/tx16-subaudio-modulation`.
Main TX-17C and TX-15V research is
**active in another worktree**
`/storage5/dev/flux-native-fsk-pdm`.
Do not stage or modify their uncommitted files.
Merge/cherry-pick only after they are committed and
resolve the common roadmap updates intentionally.

Raw RF archives, module backup, physical receipt and
offline analysis JSON reside under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
They are outside Git and must not be casually overwritten
or cleaned during other experimentation.

**Confidence summary:** useful custom FM, binary FSK,
pilot-conditioned RF phase stepping and the second CTCSS
source are now physically demonstrated. True general
complex-envelope/constellation-specified RF I/Q remains
**unproved and likely to require new hardware** absent
a completely different digital baseband ingress.
