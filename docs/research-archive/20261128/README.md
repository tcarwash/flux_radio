# Flux K6 research archive — 2026-11-28

One upstream-facing starting point for the FD6818B/KD32F328 work. This is an evidence archive, **not a release or a firmware merge**. Experimental code and failed/negative results are intentional. Do not flash or transmit merely because an experiment appears here. Distinguish original 0x4819 results from 0x4829 physical measurements, ARM emulation, offline modeling, and hypotheses.

## Suggested reading order

- [Sotto: integrated TX/RX and mic path](https://github.com/tcarwash/flux_radio/tree/33d9c6b35e14c254bdae6023f9ae7aeede67dc55) — Experimental host and module source; API28–31 development contracts.
- [Sotto: synthetic TX and RX physical qualification](https://github.com/tcarwash/flux_radio/blob/13e70a7e2ed6ae01eb88cc59d6a5bb8967f35477/docs/sotto-synth-rx31-first-physical-20261126.md) — Physical milestone, distinct from complete microphone fidelity.
- [Sotto: first intelligible microphone-to-RF result](https://github.com/tcarwash/flux_radio/blob/1418705b81642396eb76c9b87c0f22f07603ae3b/docs/sotto-gp0-first-intelligible-voice-20261126.md) — Physical voice recovered with noise; does not establish production quality.
- [Codec resource timing and memory footprint](https://github.com/tcarwash/flux_radio/blob/2a7a015939cf434cb9f85b287399ba12a0c03ef5/docs/k6-sotto-micro-gp0-timing.md) — Matched builds and model/bench timing analysis.
- [GP0 raw/popcount capture and filtering](https://github.com/tcarwash/flux_radio/blob/95b4f429b688863bbca95d62c527558f9663d280/docs/gp0-raw-popcount-physical-20261127.md) — Physical capture and separate offline fidelity work.
- [PA11/GP0 and DMA PCM producer](https://github.com/tcarwash/flux_radio/blob/94bd21ddf233542d5f80088340acf27d9b599376/docs/k6-gp0-dma-pcm-producer.md) — Pin and peripheral path investigation.
- [GP0 injection](https://github.com/tcarwash/flux_radio/blob/f734ad1643d8464a490d8812c2d4ddc95e5b1976/docs/research/gp0-injection.md) — Hardware-path investigation; see evidence limitations.
- [Live serial](https://github.com/tcarwash/flux_radio/blob/56a6088855ed277fbbd91989cfa60e9d92ddda2a/docs/k6-live-serial.md) — Protocol and host implementation.
- [Serial throughput and IQ](https://github.com/tcarwash/flux_radio/blob/1e802dc5e6f8dc85577f90b5d99a552f442c8087/docs/k6-serial-throughput.md) — Measurement and streaming source.
- [IQ coexistence with protected-stack live mutation](https://github.com/tcarwash/flux_radio/blob/2da5668de8bb7937856f77e455addd7737b77466/docs/k6-iq-live-stack-20261128.md) — Linked/virtual qualification; smaller DMA ring RF throughput remains unqualified.
- [Modulation workplan](https://github.com/tcarwash/flux_radio/blob/48bf00b5dfe408c470abf32577dd4a3352251543/docs/k6-modulation-workplan-20261124.md) — Roadmap and distinction between physical and modeled feasibility.
- [TX control combination matrix](https://github.com/tcarwash/flux_radio/blob/1070a52b2aa4c6fcf39426a784cf3201530e4d7c/docs/k6-tx-path-combination-lab-20261124.md) — Register-trace and simulator experiments.
- [CW response sweeps](https://github.com/tcarwash/flux_radio/blob/f15636e47e97e7cc2ec8d4553e8053abd801ab45/docs/k6-cw-tx-response-sweep-20261124.md) — Measured response and bounded offline model.
- [B-chip physical RF checkpoint](https://github.com/tcarwash/flux_radio/blob/c7349e4c17b0871abd810e5f5c3ecf0e0aaea2de/docs/k6-70cm-physical-rf-checkpoint-20261121.md) — Physical measurements.
- [AM model](https://github.com/tcarwash/flux_radio/tree/ae8d68bf7b135b73ba0902706ceccc66fe7e6a05) — Simulation, not RF qualification.
- [SSB model](https://github.com/tcarwash/flux_radio/tree/846933a2df27ac8b32c56b053454ccac5f4db78d) — Simulation, not RF qualification.
- [QPSK model](https://github.com/tcarwash/flux_radio/tree/5f6814116ebbbb028c632f61f29eefbd062ee5b5) — Simulation, not RF qualification.
- [OFDM model](https://github.com/tcarwash/flux_radio/tree/15611d1576a600d9402c3cb15cbec18fe9879853) — Simulation, not RF qualification.
- [SoapyFang / RFSim](https://github.com/tcarwash/flux_radio/tree/9c73d2555a747d585516013a17e6465836dc4bd4) — Virtual RF integration.

## Cross-cutting and unpublished work

- [CW, arbitrary waveform and pin/interconnect investigation](working-snapshots/ag7su-blowfang/untracked/docs/k6-tx-waveform-and-cw-research-20261123.md) — review of measured and hypothetical control points.
- [Upstream comparison / external findings](working-snapshots/ag7su-blowfang/untracked/external_findings.md) — historical audit; original chip results are leads, not B-chip proof.
- [Branch index](branch-index.tsv) — exact original tips; all 153 indexed refs reachable from GitHub.
- [Document index](document-index.md) — 276 distinct document versions, with pinned links.
- [Snapshot index](snapshot-index.json) — 28 read-only worktree snapshots containing 88 patch/untracked files, plus 69 derived JSON reports.

The working snapshots are unreviewed, potentially incomplete or stale. Apply a patch only to its listed base and read its context; the main checkout snapshot contains standalone untracked files and does not require its unpublished main tip. Three private Goal Runner workspaces were intentionally excluded; completed relevant work is in the published branches. No bulk raw SDR/IQ/audio, firmware binaries, generated builds, full SPI backups, or keys are included in the new snapshots. Derived reports may reference locally held captures; raw input is not necessarily available from GitHub. Secret-pattern and size checks were applied; they are not a comprehensive security audit. Original worktrees and local main were not changed.

Sotto gitlinks are pinned upstream revisions 598f1bce87c22ebada2b9d0d1fcfd89107b33a09 and 7715cecc0e6b3f2fbacdd17260026e12a952037a, both present in upstream main history. No upstream repository was modified.
