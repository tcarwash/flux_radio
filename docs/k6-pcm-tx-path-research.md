# PC PCM to RF transmit: path investigation

Status: source/datasheet research, 2026-11-19. No hardware registers were changed,
no firmware was flashed, and no PCM-over-RF trial was made in this investigation.
Existing experimental RF work in the separate serial-throughput checkout was preserved.

## Findings

There is enough theoretical serial capacity for 8 kHz / 16-bit mono, but a complete
sustained PCM upload and playout path has not been validated. Reliable framed echo
at 192000 baud is evidence about serial integrity, not proof of uninterrupted PCM.
The RF-side endpoint remains the main unresolved issue.

| Candidate | Evidence | What remains |
|---|---|---|
| MCU PWM audio to speaker | Implemented in `src/hal/pwm_audio.rs` in generated Aura: PA11/TIM1 CH4, DMA channel 5, filtered PWM into the speaker amplifier input | A serial PCM sink, buffering, pacing, underrun handling and audio quality tests |
| Native digital sample ingress | Generic FD6818 guide describes serial audio input controls | Identify equivalent B-chip registers, endpoint and usable board connections |
| PWM audio into RF microphone input | Existing MCU audio generation plus the radio's microphone TX path are separate working building blocks | A new analog connection, attenuation, bias isolation, routing and RF measurements |
| Tone/FSK register streaming | Existing driver supports tones and packet modulation | These are not arbitrary signed PCM samples; any oscillator-as-DAC method is speculative |

## Generic FD6818 guide lead (not a verified B-chip recipe)

The manufacturer programming guide REV.1.0.0, mirrored at
<https://www.glaver.org/blog/UV-17/FD6818.pdf>, documents:

- REG_04 bit 0 enabling MCBSP/I2S.
- REG_24 selecting GPIO sources for DIN, bit clock and frame sync.
- REG_75 configuring serial framing and master/slave operation; REG_76 includes
  serial TX/RX phase controls and receive-data selection.
- Its DMR/dPMR bypass example injects a shaped waveform through MICIN.

These descriptions establish a serial input lead, not its connection to RF TX.
Serial-interface “TX” may mean data leaving the chip rather than RF transmission.
The transmit diagram does not clearly identify a PCM input mux. The published
address map is not directly interchangeable with this radio's B-chip driver.

## Board access is a separate question

Existing local board notes (`docs/k6-fd6818-audio.md`, `docs/ht-survey.md`) identify
GP0 through R175 to MCU PB1 as the RF GPIO connection available for experiments.
They do not establish connected serial audio bit-clock and frame-sync lines.
One data wire alone is not a normal synchronous I2S link. A hidden/special mode,
another verified route, or additional connections would be needed.

The existing PA11 PWM output feeds the speaker path, not a documented MICIN path.
Speaker playback therefore cannot be treated as proof of RF modulation. An analog
bridge would have to tap the filtered signal before the speaker power amplifier,
with appropriate level/bias isolation; directly connecting speaker output to the
microphone is not the proposed design. Component values and PCB changes require
measurement and the exact board schematic, not assumptions from similarly named
Quansheng UV-K6 projects.

## Firmware-only alternatives: hypotheses, not capabilities

`fd6818.rs` has tone generation and frequency/gain controls; it does not implement
a PCM sample-write operation. Earlier legacy-chip experiments recorded phase
continuity but also limitations (including a silent second tone generator), in
`docs/k6-characteristics.md`. These observations must not be promoted to verified
B-chip behavior.

A possible research experiment is to determine whether a tone oscillator can be
held at a known phase and its gain changed into a useful signed modulation sample.
That needs evidence for zero-frequency behavior, phase control, both polarities,
filter/DC response and update latency. Frequency-word changes alone generate
frequency changes, not arbitrary PCM amplitudes. There is no basis yet for claiming
voice playback or arbitrary-waveform transmission through that method.

The legacy keyed register-write measurement around 117 us is already close to an
8 kHz sample period of 125 us, before other work. It is neither a B-chip benchmark
nor evidence that sample-by-sample register modulation will work. Faster bus
transactions would also need latch/settling and RF-output validation.

## Practical next experiments

1. Implement PC PCM -> MCU buffer -> existing PWM speaker playback, without RF.
   Measure upload integrity, sample rate, underruns, startup buffering and clock
   drift. Start with 8 kHz mono and explicitly test both 8-bit and 16-bit transport.
   At 192000 baud, 96-byte PCM chunks plus 8-byte framing need about 17.33 kB/s
   for 16-bit PCM, leaving only about 9.7% line capacity for other upstream work.
2. Inventory candidate B-chip digital-audio controls against known driver use
   before any writes. Establish whether a serial clock/test pattern can be exposed
   on the accessible GPIO with RF disabled. Do not blindly copy the generic guide's
   REG_75/76 values: local notes identify conflicting register functions.
3. Prove what the digital input feeds (DAC, TX DSP, loopback or something else),
   then establish physical clock/data routing. Treat a PCB connection requirement
   as an independent result, even if the silicon has the feature.
4. If hardware modifications are acceptable, characterize a filtered PWM -> MICIN
   analog bridge. This is a more conventional endpoint to investigate than assuming
   a hidden signed-PCM register exists, but it remains an unbuilt proposal here.

A streaming transmitter would also need finite playout, silence on underrun,
shutdown on host loss, independently verified TX timeout and normal station
identification. Those are implementation acceptance criteria, not demonstrated
properties of the current receive-only capture code.

## Source provenance

- Generated Aura `src/hal/pwm_audio.rs`: actual PWM/DMA implementation and routing notes.
- Generated Aura `src/drivers/fd6818.rs`: implemented mic, tone and modulation controls.
- `docs/k6-fd6818-audio.md`: guide address mismatches and GP0/PB1 board evidence.
- `docs/ht-survey.md`: microphone/speaker/MCU separation.
- `docs/k6-characteristics.md`: legacy-chip register timing and oscillator measurements.
- FD6818 REV.1.0.0 manufacturer guide, printed pages 2, 38, 57, 59, 67–68.
- Beken's BK4819 product page <https://www.bekencorp.com/en/goods/detail/cid/50.html>
  is related-family context, not documentation of an accessible PCM interface on
  this particular FD6818B board.
