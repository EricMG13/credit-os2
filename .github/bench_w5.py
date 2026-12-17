"""W5 hosted benchmark: cold/warm latency, peak RSS, traced peak at 120 runs (temporary)."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from deploy_workflow import derived
from tools.benchmark_library_coverage_db import Fixture, _count_io, _prepare_layout, _publish, _temp_root

WORKER = """
import json, resource, sys, time, tracemalloc
from pathlib import Path
from deploy_workflow.inbox.layout import Layout
from react_frontend.library import library_index_reply
layout = Layout(Path(sys.argv[1]))
trace = sys.argv[2] == "traced"
for phase in ("cold", "warm"):
    if phase == "warm":
        library_index_reply(layout)
    if trace:
        tracemalloc.start(); tracemalloc.reset_peak()
    start = time.perf_counter()
    reply = library_index_reply(layout)
    ms = 1000 * (time.perf_counter() - start)
    peak = tracemalloc.get_traced_memory()[1] if trace else None
    if trace:
        tracemalloc.stop()
    assert reply.status == 200 and len(reply.body["catalogue"]["real"]) == 120
    print(json.dumps(dict(rev=sys.argv[4], mode=sys.argv[2], sample=int(sys.argv[3]), phase=phase,
          ms=round(ms, 3), peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          traced_peak_bytes=peak)), flush=True)
"""

rev = sys.argv[1]
samples = int(sys.argv[2])
for sample in range(1, samples + 1):
    for mode in ("plain", "traced"):
        with TemporaryDirectory(dir=_temp_root(), prefix="w5-") as root:
            layout = _prepare_layout(Path(root).resolve())
            with _count_io(layout, count_opens=False), derived.reuse(derived.Derived()):
                fixture = Fixture.create(layout, 120)
                for index in range(120):
                    fixture.add_run(index)
                _publish(layout.engine, 120)
            subprocess.run([sys.executable, "-c", WORKER, str(layout.root), mode, str(sample), rev], check=True)
