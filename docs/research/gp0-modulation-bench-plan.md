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
- [ ] Scope confirms electrical GP0 output disable
- [ ] Independent GPIO timing/voltage captures
- [ ] Dummy load, attenuation, independent IQ/spectrum monitor
- [ ] Operator-approved isolated RF test / physical stop
- [ ] Native CDCSS positive-control capture
- [ ] Measured GP0 pattern ↔ RF modulation correlation
- [ ] Post-RF hardware and firmware state verified

Until the gates pass, **digital input is verified; external
CDCSS modulation remains unverified**.
