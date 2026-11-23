# Flux TX-16D — CTCSS gate-phase trial: repeatable but unexplained

**Physical date:** 2026-11-23, approximately 03:43 PST.
**Protocol frozen before physical RF in Git commit `f831399`.**
K6 B-chip 0x4829, firmware `95d6b260d4122287`,
dummy-loaded 433.500-MHz RF and RTL-SDR at 1.024 MS/s.
Both physical runs were independent and preserved with unique raw
RF IQ SHA256 digests, not retries on the same recording.

## Result: three precommitted oscillator hypotheses did NOT qualify

The REG_51 source enable/gate toggled under one continuously keyed
PA. REG_07 was held at the same 100-Hz CTCSS word (2064). The
radio reported `tx16d n=9 subaudio phase-gate complete` and returned
9 in both trials. Real RF present for 1.329s; ON median deviation
about **561.8 Hz**, OFF AC RMS about **55 Hz**, ON/OFF ratio ≈10.1×.
All source and signal qualification checks passed.

The phase comparator fit its effective 100-Hz clock using ONLY
pilot ON0 and ON1. Three independent reenabled ON windows were held
out. The experiment deliberately compared free-running, freeze and
reset-at-enable models with frozen **≤30° RMS** best score and
**≥25°** separation from runner-up.

| Candidate model | Run 01 phase RMS | Run 02 phase RMS | Qualified? |
|---|---:|---:|---|
| Free-running through REG_51 OFF | **63.994°** | **≈64.01°** | **No** |
| Frozen oscillator while OFF | 139.360° | ≈139.33° | **No** |
| Fixed-phase restart on enable | 137.052° | ≈137.08° | **No** |

**Do not label this a phase-reset or free-running success.**
Free-running was the closest of three *insufficient* models.

### Strong secondary physical observation: deterministic phase differences

Despite no model passing, both recordings have nearly exactly
identical **relative ON phases** (after removing each recording's
arbitrary initial receiver phase). The five fitted global phases
relative to ON0 are approximately:

| ON window | Run 01 relative phase | Run 02 relative phase |
|---|---:|---:|
| ON0 | 0° | 0° |
| ON1 | +114.00° | +114.00° |
| ON2 | −151.82° | −151.78° |
| ON3 | +135.19° | +135.16° |
| ON4 | +168.48° | +168.44° |

Cross-run agreement is **approximately 0.05° or better** for the
relative phase offsets even though the **absolute observed phase
is quite different** between separate emissions.
This behavior strongly suggests reproducible frequency-conditioned
or gate-conditioned phase changes, an unmodeled hardware state
machine or DSP filter/transient effect. It might also reflect
nominal-versus-actual edge timing, which has **not yet** been
independently recovered from an RF amplitude envelope.

**Exploratory diagnostic after the frozen result:** at the
nominal start of each ON region, local audio phases relative to
the programmed ON start were approximately
`[7.55°, 8.65°, 98.42°, −123.28°, −167.10°]` in run01;
run02 differences were ~0.4° or less.
In a simple reset-to-constant-phase model all five would be
equal. Their deterministic variation should be explored without
revising the locked three-model result in place.

Note: the recovered quantity is the **FM discriminator's
100-Hz audio oscillator phase**, not measured absolute
RF carrier phase, nor proof of independent RF I/Q.

## Physical artifacts and safe hardware restoration

The compiled temporary TX module was 895 bytes,
SHA256 `512974a8ab250ea0cca30aa0860b2dc4a3d9b7ed9dbaf0246b17c6eaf6797b27`.
Both RF bursts used one 1800-ms leased TX, with
no native FSK FIFO, PLL register, MICIN or APC writes.

All originals preserved under:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

| Artifact | SHA256 or purpose |
|---|---|
| `tx16d-phase-run01.npy` | `e78ed133cbfa3592bc55dab04eb46acb33c7aedfe7110c9c91f1e79b80378dcc` |
| `tx16d-phase-run02.npy` | `d318f477fa1853aaad8af12117913f6c2becff60fdf12b3b1ce5bb8cbe37bd17` |
| `tx16d-phase-runNN.json` | Complete firmware return, original slot and VFO recovery receipts |
| `slot30-before-tx16d-phase-runNN.k6m` | Original full signed module |
| `tx16d-phase-runNN-phase-v1.json` | Frozen pilot/heldout three-model phase scores + source IQ SHA |

Original signed slot-30 code SHA256:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
Both executions restored exactly this signed executable and
both original 144.390-MHz VFOs; TX idle after each.
No MCU firmware image flashed; no raw SPI sector cleared.

## Follow-up: separate analysis/protocol, not a post-hoc pass

- **TX-16D2 audio envelope edge timing:** recover the true
  *CTCSS* ON/OFF edges, not only RF PA rise; compare to the
  nominal module delay schedule. The initial 17-ms window margins
  should prevent moderate edge shifts, but phase-model errors
  cannot be attributed exclusively to RFIC oscillator until
  independently measured.
- **TX-16D3 alternate OFF-gap order and new blinded pilot/holdout:**
  replay across a permutation to test whether relative phase
  depends on OFF length, accumulated state or fixed ON count.
  Freeze predictions *before* any new TX; avoid self-confirming
  a fitted phase offset on this same recording.
- **REG_07 bank investigation:** the chip has a separate CTCSS
  tail bank and its own reset behavior; check if the primary
  tone shares clock/phase logic with subaudio receive-side
  state machinery.
- **TX-16E DCS digital stream path** remains an independent
  modulation candidate. The failed three-model TX16D experiment
  does not weaken the independently verified TX16A/B/C
  frequency, gain and simultaneous FM results.

Reanalysis is read-only and non-overwriting:

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
python3 tools/k6_tx16d_ctcss_phase_analyze.py \
 --iq ~/flux-bench/tx-injection-20261122/tone-oscillator/tx16d-phase-run01.npy \
 --out /tmp/tx16d-new-unique-analysis.json
```
