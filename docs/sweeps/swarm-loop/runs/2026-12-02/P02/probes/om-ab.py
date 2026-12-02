"""A/B timing of cpos_forecast.model_files on the om fixture. Usage: python om-ab.py ROOT (ROOT holds src/ and tests/)."""
import statistics, sys, time
root = sys.argv[1]; sys.path[:0] = [root + "/tests", root + "/src"]
import importlib.util as u
spec = u.spec_from_file_location("omm", "/home/user/credit-os2/docs/sweeps/swarm-loop/runs/2026-12-02/P02/probes/om-fixture.py")
m = u.module_from_spec(spec); spec.loader.exec_module(m)
from deploy_workflow.owners import cpos_forecast as cf
print(cf.__file__)
for label, kw in (("history=False", {}), ("history=True", {"history": True})):
    f = lambda: cf.model_files(m.CP1, m.HAND, **kw)
    f(); out = []
    for _ in range(5):
        t = time.perf_counter()
        for _ in range(100): f()
        out.append((time.perf_counter() - t) / 100 * 1e3)
    q = statistics.quantiles(out, n=4, method="inclusive")
    print(label, f"median {statistics.median(out):.3f} ms IQR {q[2]-q[0]:.3f}", [round(x, 3) for x in out])
