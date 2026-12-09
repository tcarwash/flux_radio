# UV-21 Flux module coverage — source inventory and real blockers

**Status:** source-reviewed and emulator-scoped. No radio modules installed, no physical UV-21 acceptance. A source compiling is not proof of RF/UI parity.

## Inventory

| Category | Count |
|---|---:|
| K6 catalog/user-facing entries | 33 |
| K6 module C source files (including experiments) | 156 |
| Shared-source U2M/K6M build entries | 3 |
| UV-21 native diagnostic modules | 3 |
| User-facing modules with a bounded shared port | 1 |
| User-facing modules with only shared policy/subset | 1 |
| User-facing modules requiring additional services | 31 |
| K6 research sources not in the user catalog | 123 |

## Full curated K6 catalog

| Module | Current UV-21 state | Specific missing service or qualification |
|---|---|---|
| `aprs` | needs-adapter | K6 APRS AFSK sample acquisition is not available to U2M modules |
| `aprs-gps-sync` | needs-adapter | UV-21 lacks K6's APRS position and UTC settings services |
| `aprs-beacon` | needs-adapter | AX.25 AFSK TX and configured identity require separately validated TX backend |
| `aprs-kiss-rx` | needs-adapter | KISS packet RX requires a validated AF/FSK acquisition and cable transport |
| `cardlink` | needs-adapter | native frame FSK RX/TX, safe card storage and Data service not available |
| `explore_scan` | needs-adapter | UV-21 API2 text/progress and key-cancel exist; K6 EXPLORE candidate engine, decoded-signal actions, navigation and repeater storage are not ported |
| `surf` | needs-adapter | shared partial lens/peaks, not complete K6 SURF app/input lifecycle |
| `gw` | needs-adapter | UV-21 API2 supports text/progress/key-cancel, but Groundwave needs shared sprite/scene rendering, rich game controls and validated Data transport |
| `rflimits` | portable-bounded-subset | Shared original K6 RSSI/REG0C measurement kernel; UV-21 receives only at allowed band centers. |
| `rfbaseb` | needs-adapter | K6 FD6818B GP0 IF survey and receiver setup; no proven UV-21 stream |
| `rffskrx` | needs-adapter | U2M lacks signed module-managed RF FSK RX FIFO service |
| `rffsktx` | needs-adapter | U2M module PA/TX service deliberately unavailable |
| `aisclk` | needs-adapter | K6 AIS timing/IF and UTC clock source not exposed on UV-21 |
| `aisships` | needs-adapter | K6 IF burst capture and AIS decode input not exposed |
| `alarm` | needs-adapter | UTC wallclock/notification speaker and cancel UI services absent |
| `clkget` | needs-adapter | K6 host clock_get not in U2M API |
| `cwkey` | needs-adapter | keyed carrier RF output and PA not qualified |
| `cwlisten` | needs-adapter | K6 tone-gate polling is now behind a shared timed event interface, and the Morse decoder is common Flux code; UV-21 has NO verified module tone input or live CW receive adapter |
| `dmrrx` | needs-adapter | K6 GP0 capture/DMA/decoder stream absent on UV-21 |
| `ft8rx` | needs-adapter | K6 GP0 DMA IF stream and phase timing absent on UV-21 |
| `ft8tx` | needs-adapter | TX disabled and K6's bench-specific modulation not portable |
| `midi` | needs-adapter | U2M API2 has basic LCD/key-cancel but no K6 speaker PWM/tone/timer service or music transport |
| `morse` | needs-adapter | MCW paddle needs TX, key and audio services |
| `pocsag` | needs-adapter | K6 IF sample stream/FSK detector needs UV-21 acquisition validation |
| `rangerx` | needs-adapter | K6 raw FSK receive GPIO timing not available |
| `rangetx` | needs-adapter | direct FSK transmitter and PA unavailable |
| `rtls` | needs-adapter | K6 repeater journal/memory flash service absent; cannot repurpose factory NOR |
| `rxmap` | shared-policy-subset | RX Survey already shares original K6 RX MAP bin acquisition; it is not the full RX Map app. |
| `samerx` | needs-adapter | K6 raw FSK audio sampler and SAME decode input not available |
| `stockfont` | needs-adapter | K6 factory font layout/SPI font and mono LCD glyph API differ |
| `wsprbcn` | needs-adapter | TX disabled; K6's legacy experimental FM-FSK behavior not portable |
| `wspriq` | needs-adapter | K6 IF DMA/stream transport absent on UV-21 |
| `wsprtx` | needs-adapter | TX disabled; legacy experimental FM-FSK is not WSPR RF |

## Native U2M diagnostics (not K6 feature-pack parity)

- `hello` — UV-21-native reference diagnostic, not a portable K6 userland module.
- `apiprobe` — UV-21-native reference diagnostic, not a portable K6 userland module.
- `rssimon` — UV-21-native reference diagnostic, not a portable K6 userland module.

## All K6 source files (conservative static evidence)

| Source | Curated entries | Risk evidence | Audit status |
|---|---|---|---|
| `acarsfsk.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `acarsfsk_am.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `acrprobe.c` | — | board-mmio-or-dma | research-unreviewed |
| `afsweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aiscap.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `aiscap_acars.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aiscap_census.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aiscap_dual.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aiscap_fm.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aiscap_sweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `aisclk.c` | aisclk | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write, chip-specific-sampling | curated-reviewed |
| `aisships.c` | aisships | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write, chip-specific-sampling | curated-reviewed |
| `alarm.c` | alarm | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `aprsapp.c` | aprs | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `aprsbeacon.c` | aprs-beacon | transmit-api, k6-persistent-storage, k6-ui, k6-host-service | curated-reviewed |
| `aprsclk.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsclk_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsdfsk.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsdfsk_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfsk.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfsk_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfskb.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfskb_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfskd_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsfsks_440.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsgpssync.c` | aprs-gps-sync | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `aprsif8cap.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `aprsifbcal.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsifbcal8.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprsifbdisc.c` | — | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `aprskissrx.c` | aprs-kiss-rx | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `bandreg.c` | — | k6-host-service | research-unreviewed |
| `cardlink.c` | cardlink | transmit-api, k6-persistent-storage, k6-ui, k6-host-service | curated-reviewed |
| `clkget.c` | clkget | k6-ui, k6-host-service | curated-reviewed |
| `ctcssprobe.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `cwkey.c` | cwkey | transmit-api, k6-ui, k6-host-service | curated-reviewed |
| `cwlisten.c` | cwlisten | k6-ui, k6-host-service | curated-reviewed |
| `cwlisten_lo.c` | — | k6-host-service | research-unreviewed |
| `cwprobe.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acars.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acars6.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acars6am.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acarsb.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acarsc.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acarsd.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_acarse.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_dmr.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_dmr2.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_dmr3.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_dmr4.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dfskcap_dmr5.c` | — | k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `dmashare.c` | — | board-mmio-or-dma, k6-host-service | research-unreviewed |
| `dmrcap.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `dmrdet.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `dmrrx.c` | dmrrx | board-mmio-or-dma, k6-host-service, raw-register-write | curated-reviewed |
| `dogfault.c` | — | manual RF/API review needed | research-unreviewed |
| `dogtx.c` | — | transmit-api, k6-host-service | research-unreviewed |
| `edtrial.c` | — | transmit-api, board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service | research-unreviewed |
| `explore_scan.c` | explore_scan | board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `fdirq.c` | — | board-mmio-or-dma | research-unreviewed |
| `fdtick.c` | — | board-mmio-or-dma | research-unreviewed |
| `fdtime.c` | — | board-mmio-or-dma | research-unreviewed |
| `fesw.c` | — | board-mmio-or-dma, k6-host-service | research-unreviewed |
| `fesw_vhf.c` | — | board-mmio-or-dma, k6-host-service | research-unreviewed |
| `fskaprs.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `fskbcap.c` | — | k6-ui, k6-host-service | research-unreviewed |
| `ft8rx.c` | ft8rx | k6-ui, k6-host-service, chip-specific-sampling | curated-reviewed |
| `ft8tx.c` | ft8tx | transmit-api, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `ft8wf.c` | — | k6-host-service, chip-specific-sampling | research-unreviewed |
| `ft8wf_inv.c` | — | k6-host-service | research-unreviewed |
| `gp0cap.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `gp0cap_afc.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `gp0dma.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `gp0fm.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `gp0raw.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `gp0sweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `gp0tone.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `gw.c` | — | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `gw_answer.c` | — | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `gw_auto.c` | — | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `gw_call.c` | — | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | research-unreviewed |
| `gw_flux.c` | gw | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `hello.c` | — | manual RF/API review needed | research-unreviewed |
| `hfprobe.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `hostprobe.c` | — | k6-ui, k6-host-service | research-unreviewed |
| `i2scap.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `i2sprobe.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `ifbench.c` | — | k6-host-service | research-unreviewed |
| `ifcal.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `ifcapture.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `ifcarrierb.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `iflive.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_ffsk.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_fsweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_g2.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_h1200.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_h1350.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_h1440.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_h1500.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_h1600.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_k6t.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `iflive_tsweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `ifpager_emu.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `ifsurveyb.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `ifsurveyfm.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `libls.c` | — | k6-persistent-storage | research-unreviewed |
| `loram.c` | — | manual RF/API review needed | research-unreviewed |
| `midi.c` | midi | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `morse.c` | morse | transmit-api, board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `pfprobe.c` | — | board-mmio-or-dma | research-unreviewed |
| `pfprobe_hsi.c` | — | board-mmio-or-dma | research-unreviewed |
| `pfprobe_m2.c` | — | board-mmio-or-dma | research-unreviewed |
| `pfprobe_pf.c` | — | board-mmio-or-dma | research-unreviewed |
| `pocdump.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `pocdump_1200.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `pocsag.c` | pocsag | k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `pocsag_440.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `ramprobe.c` | — | manual RF/API review needed | research-unreviewed |
| `rangerx.c` | rangerx | board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `rangerx_b.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `rangerx_d.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `rangetx.c` | rangetx | transmit-api, board-mmio-or-dma, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `rangetx_lo.c` | — | transmit-api, board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `refcal.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write, chip-specific-sampling | research-unreviewed |
| `refcalb.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `remapsoak.c` | — | board-mmio-or-dma | research-unreviewed |
| `remapspeed.c` | — | board-mmio-or-dma | research-unreviewed |
| `rfbaseb.c` | rfbaseb | board-mmio-or-dma, k6-host-service, raw-register-write | curated-reviewed |
| `rffsklab.c` | — | transmit-api, k6-persistent-storage, k6-ui | research-unreviewed |
| `rffskrx.c` | rffskrx | k6-ui, k6-host-service | curated-reviewed |
| `rffsktx.c` | rffsktx | transmit-api, k6-persistent-storage, k6-ui, k6-host-service | curated-reviewed |
| `rflimits.c` | rflimits | k6-ui, k6-host-service | curated-reviewed |
| `rtls.c` | rtls | k6-persistent-storage, k6-ui | curated-reviewed |
| `rxmap.c` | rxmap | k6-ui, k6-host-service | curated-reviewed |
| `samecap.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `samecap_nwr.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `samedf.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `samerx.c` | samerx | k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `samerx_440.c` | — | k6-host-service, raw-register-write | research-unreviewed |
| `scan.c` | — | k6-host-service | research-unreviewed |
| `settle.c` | — | k6-host-service | research-unreviewed |
| `spksweep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `stockfont.c` | stockfont | board-mmio-or-dma, k6-ui, k6-host-service | curated-reviewed |
| `surf.c` | surf | board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service | curated-reviewed |
| `surfauto.c` | — | board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service | research-unreviewed |
| `surfkeys.c` | — | board-mmio-or-dma, k6-persistent-storage, k6-ui, k6-host-service | research-unreviewed |
| `tonewr.c` | — | transmit-api, board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `vecprobe.c` | — | board-mmio-or-dma | research-unreviewed |
| `vectab.c` | — | manual RF/API review needed | research-unreviewed |
| `vfo.c` | — | k6-persistent-storage, k6-ui, k6-host-service | research-unreviewed |
| `wsprbcn.c` | wsprbcn | transmit-api, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `wspriq.c` | wspriq | k6-ui, k6-host-service, chip-specific-sampling | curated-reviewed |
| `wsprtx.c` | wsprtx | transmit-api, k6-ui, k6-host-service, raw-register-write | curated-reviewed |
| `xdmrlisten.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |
| `xtalstep.c` | — | board-mmio-or-dma, k6-host-service, raw-register-write | research-unreviewed |

## Admission rules and immediate port work

1. No binary crosses K6M/ARMv6-M ↔ U2M/ARMv7E-M. Builds are unsigned and non-installable until target-native signing and physical gates.
2. The U2M module API currently provides a shared RX telemetry/tuning prefix, not K6 screen/key, store, managed FSK, sample-stream, time or transmit services.
3. GP0/DMA and direct GPIO/clock modules must never be sideloaded as-is. Their reusable algorithms can move into common source with a real UV-21 input adapter.
4. Native firmware features (VFO, Designer colors) do not automatically provide matching module API callbacks.
5. Next focus: priority 1 = complete portable RF Limits and RX Map/EXPLORE UI, priority 2 = game/display + input + speaker API, priority 3 = memory/UTC APIs, priority 4 = real audio/IF/FSK acquisition and Data; TX last with separate safety review.

Generated from `tools/flux_module_coverage.py` and the current manifests. Update the curated blocker dictionary whenever `config/flux-catalog.json` changes.
