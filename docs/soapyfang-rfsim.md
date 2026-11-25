# RFSim propagation in SoapyFang

The SoapyFang RF source factory supports an optional, RX-only
`rfsim:JSON` source. It wraps any existing IQ source with RFSim's
persistent propagation timeline **before** the ChipModel receiver.
No physical transmitter is ever opened.

Run in this SoapyFang development worktree:

```sh
cd /storage5/dev/flux-soapyfang-modlab-20261124
PYTHONPATH="$HOME/dev/rfsim" python -m pytest -q \
   tests/test_k6_rfsim_source.py tests/test_k6_soapyfang_modlab.py
```

Source spec:

```text
rfsim:{"source":"synthetic","profile":"mobile-urban","duration_s":120,"seed":7,"snr_db":20}
```

For archived IQ, the wrapped source can be
`npy:/path/to/archive.npy` or `sigmf:/path/to/archive` and
the normal RF rate/frequency requirements for those sources still apply.
Available session profiles include fixed, fixed-fringe, knife-edge,
aircraft-flutter, pedestrian, mobile-rural, mobile-urban,
mobile-bad-urban and mobile-hilly.

The wrapper is duck-typed to the SoapyFang IqSource interface:
`read(n)`, `skip(n)`, `tune(hz)`, `close()`, `rate`,
`center_hz` and `dbm_offset`. Its channel state moves in sample
time across read calls. A 32-sample causal FIR group latency is added
when fractional delays are present; this yields the same IQ whether
the caller reads one large buffer or several smaller buffers.

This integration is **only in research/soapyfang-modlab-20261124** until
the SoapyFang branch is selected for the Flux mainline merge. It depends
on an installed or PYTHONPATH-accessible `rfsim` Python package. Existing
sources work as before if the wrapper is not selected.

The Radio hardware model, radio-specific IF filters, receiver squelch
and other features remain SoapyFang's responsibility. RFSim only
models propagation between virtual IQ endpoints and configured noise.

All new tests operate against virtual sources, not a physical SDR.
