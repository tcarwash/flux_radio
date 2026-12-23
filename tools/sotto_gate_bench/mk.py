# mk.py OUT GAIN BENCH_MS : build the gate voice module
import sys; from pathlib import Path
G='/storage5/dev/flux-sotto-voice-build-gate-20261223'; sys.path[:0]=[G+'/tools',G]
from k6_sotto_module import build
c,e=build(True,gp0_irq_tx=True,ram_micro=True,gp0_pga_code=31,gate_gain=int(sys.argv[2]),bench_ms=int(sys.argv[3]),host_arena_bytes=14976)
Path(sys.argv[1]).write_bytes(c); print(len(c),e)
