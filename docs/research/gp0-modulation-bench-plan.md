# Flux K6 GP0 / CDCSS modulation — supervised bench plan

Status: **research plan, not a completed RF test**. Active research branch:
`research/gp0-live`. Current physical evidence supports MCU PB1 weak-pull
digital input at RFIC `REG_0A[0]`; `REG_51[14]` bit retention
(`9037→d037→9037`); RX-only status and register restoration.
Neither observation proves GP0 feeds a transmitter modulator.

## Register evidence and test limitations

- BK4819v3 list `https://alfaexploit.com/files/BK4819V3Registers_List_20201218.pdf`
  describes `REG_51[14]` as GPIO0 external CDCSS data input.
- Some BK4819 application-note translations name GPIO6/PIN2 instead.
- FD6818 REV 1.0.0 guide `https://www.glaver.org/blog/UV-17/FD6818.pdf`
  labels bit 14 reserved. FD6818B ID `0x4829` behavior is not
  adequately documented. Guide GPIO register addresses differ from
  current Flux B-chip driver (`REG_33/34` on the radio).
- **The physical baseline `REG_51=9037` has `bit 12=1`, selecting
  CTCSS, not CDCSS.** The disputed external selector specifically
  concerns CDCSS. A readback in RX/CTCSS mode cannot validate it.
- No independent *TX modulation* observable was found through the
  current RX-only API; `REG_0A` is digital input state and `REG_60`
  is not a TX waveform sample.

## Gate A: physical GPIO/electrical checks, receive only

An operator at the bench verifies board revision and actual schematic
net CTCSS: MCU PB1 — R175 (~100 ohms) — FD6818B GP0. Use a
high-impedance properly grounded/isolated scope to examine both
sides of R175 and supply rails, checking DC levels before toggling.
The radio is kept in RX, with PA/TX disabled. Confirm that GP0
becomes *electrically* high impedance when `REG_33[8]` disables
RFIC output; **register readback is not proof of tri-state**.

With scope installed, the existing `gp0loop` and `gp0step`
weak-input-pull modules may be used to capture edge voltage,
rise/fall, ringing and coupling while keeping PB1 in MCU input
mode. Save observed levels, board/revision, channel wiring, times
and after-test state. Stop for unexpected voltage, contention,
grounding problems or interference. **Do not enable MCU push-pull,
open-drain, or timer/DMA output until Gate A is verified.**
Do not connect an external generator without checking levels.

## Gate A capture aid: Hantek 2D72 + slow GP0 module

The local Hantek UI31 companion has a two-channel recording mode at a
**nominal 1 kS/s/channel**, with **raw, uncalibrated 0–255 ADC codes**.
Those captures can test coarse correlation only. The Hantek instrument's
*physical* screen, calibrated vertical settings, and a separate DMM are
still needed to establish safe voltages; its companion CSV is not a
voltage/current meter or a fast-edge oscilloscope. Channel grounds may
be common and must be checked before connecting either probe. Never
connect scope grounds across different points in the circuit.

**On the local bench, after verifying board and ground references:**

1. Connect CH1 tip to MCU PB1 side of R175 and CH2 tip to RFIC GP0
   side, both grounds to a verified **common circuit ground**. Confirm
   actual board wiring and R175 resistance without relying on a generic
   schematic. With power restored and RX idle, read DC levels using a
   calibrated instrument. Stop if any measurement is out of range.
2. On Hantek, enable both channels in the factory scope, select the
   documented index-22 timebase and enter the launcher. In the companion
   Acquisition Lab start a **3–5 second temporary ROLL** recording.
3. With recording already running, invoke `gp0scope` once using Flux's
   live serial `run-ram` command. The module needs FD6818B `0x4829`,
   `REG_33=0x9000`, `REG_34=0x0000`, `REG_51=0x9037`, PB1 input,
   and awake RX. It disables the RFIC GP0 output, alternates only
   weak MCU pull-down/up for **32 levels at >=20 ms nominal each**,
   checks both digital inputs, and restores the original settings.
   It does **not** enable TX, change PB1 output mode, or write SPI library.
   The actual dwell may exceed 20 ms because of SPI safety reads.
4. Stop/finalize the Hantek recording and select **Audit & export CSV**.
   Keep both `.bin` and `.jsonl` provenance files; the CSV does not
   prove transport integrity by itself. Channel order matters: CH1 PB1,
   CH2 GP0. If the module returns anything except `1`, stop and perform
   independent read-only register/status checks before rerunning.
5. Analyze the exported Hantek CSV offline:

   ```bash
   python3 tools/k6_gp0_scope.py /path/to/trace.csv \
     --json /path/to/new-gp0-scope-report.json
   ```

   This checks sample continuity, raw amplitude/transition counts and
   coarse correlation within +/-5 **nominal** 1 ms sample offsets.
   `raw_levels_track=true` is **not Gate A clearance**; tool reports
   `gate_a_cleared=false` unconditionally. The electrical stop criteria
   require independently calibrated voltage/rail measurements on both
   sides, assurance that the RFIC output is actually high impedance,
   and assessment of ringing/edge speed at a suitable higher sample rate.
   R175 current estimates require independent simultaneous calibrated
   volts and a measured resistor value; **never infer current from ADC
   code differences**. Verify the register/power baseline afterward.

The live RAM execution syntax, used **only while the operator is at the
bench and the probes are safe**, is:

```bash
python3 tools/k6_live.py --port /dev/ttyUSB0 run-ram \
  c/k6/mod/gp0scope.c --cable-only --timeout 15
```

If the build uses an authenticated module key rather than cable-only
mode, use the existing `--key-file` workflow instead. Never run the
serial observer simultaneously on the same port. Hardware/oscilloscope
connection and a successful tested command are not yet claimed.

## Gate B: externally monitored isolated RF comparison

**Not yet implemented or approved.** Requires a separate explicit
operator decision, an on-site licensed operator and physical abort,
a properly rated 50-ohm dummy load for all possible transmitter
power, and safely attenuated/isolated RF sampling to an independent
SDR or spectrum analyzer. No antenna radiating during tests. Monitor
RF power or PA current where available.

1. Capture a native **CDCSS transmitter positive control** at
   known low power into the dummy load, checking actual DCS code
   and subaudio deviation independently.
2. Return to RX; verify GPIO safety. Prepare a local-only bounded
   module with transmitter watchdog, PA-off setup and exact restore.
   No such TX module is currently in this branch.
3. With known CDCSS mode (`REG_51[12]=0`) and otherwise fixed
   radio configuration, compare `REG_51[14]` on/off while feeding
   a known, independently timed GP0 pattern that passed Gate A.
   Use repeated A-B-A or B-A-B captures, not a lone register read.
4. Measure *RF* DCS/sideband/phase/deviation correlation with the
   injected pattern, and compare with native-CDCSS reference.
   A static GP0 level might produce no measurable sidebands;
   such a null result cannot prove the path absent. Possible
   failure explanations include GPIO6 mapping, a reserved mux,
   missing CDCSS enable, filtering, clocking or wrong amplitude.

**Pass condition:** controlled GP0 pattern has a repeatable,
independently measured effect on RF CDCSS modulation, with the
positive control captured and all registers restored. Reading
`REG_51=d037`, `REG_0A[0]` or RX detector `REG_60` is not
a modulation pass.

## Stop and recovery gates

Immediately stop for unexpected PA/TX, PTT/power/key changes,
RF escaping dummy load, unsafe measured levels, loss of independent
receiver/monitor, guard violations, restore failure (`-7`),
serial disconnect, or uncertain run completion. **Never blindly
retry** a module with unknown execution outcome.

Restore PB1 weak pulls first, original `REG_51` second, original
`REG_33` last; verify `REG_34`. A separate read-only `gp0input`
(slot 24 on this radio) should verify `REG_33=9000`,
`REG_34=0000`, `REG_51=9037`, `REG_0A=0000` and zero edges
for the known RX configuration. Verify original VFOs, RX idle,
unchanged 26 library objects, original 2 MiB SPI backup and exact
rollback firmware available. Firmware flashing is not part of
this experiment.

## Readiness

- [x] GP0 digital input control demonstrated
- [x] REG_51[14] writable/readable and restored
- [x] RX-only live serial/RAM module workflow
- [x] Guard and cleanup host tests
- [x] Bounded 20 ms weak-pull GP0 scope module with mocked abort/restore tests
- [x] Hantek dual-channel raw-CSV comparison (explicitly not calibrated volts)
- [ ] Operator-verified CH1/CH2 probe grounds and calibrated DC levels
- [ ] Scope confirms electrical GP0 output disable
- [ ] Independent GPIO timing/voltage captures
- [ ] Dummy load, attenuation, independent IQ/spectrum monitor
- [ ] Operator-approved isolated RF test / physical stop
- [ ] Native CDCSS positive-control capture
- [ ] Measured GP0 pattern ↔ RF modulation correlation
- [ ] Post-RF hardware and firmware state verified

Until the gates pass, **digital input is verified; external
CDCSS modulation remains unverified**.
