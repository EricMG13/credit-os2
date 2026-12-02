"""Measurement harness (om): timing K=5 after 1 warm-up, tracemalloc, call counts. Offline."""
import cProfile, collections, json, pstats, statistics, sys, time, tracemalloc
sys.path[:0] = ["tests", "src"]
import test_cpos_periods as tp
import test_cpos_cp1_check as tc
from deploy_workflow.owners import cpos_forecast as cf, cpos_periods as cpp, cpos_cp1_check as cc

DATES = """
| Period | Start | End |
| --- | --- | --- |
| FY2024 | 2024-01-01 | 2024-12-31 |
| FY2023 | 2023-01-01 | 2023-12-31 |
| 9M 2025 | 2025-01-01 | 2025-09-30 |
| 9M 2024 | 2024-01-01 | 2024-09-30 |
| Q3 2025 | 2025-07-01 | 2025-09-30 |
| Q3 2024 revised | 2024-07-01 | 2024-09-30 |
"""
CP1 = ("## Findings\n\n" + tp.CP1 + "\n" + DATES).encode()
HAND = tp.named_block(years=[{"year": 2025 + i, "start": f"{2025 + i}-01-01", "end": f"{2025 + i}-12-31"} for i in range(3)]).encode()
def mf(): return cf.model_files(CP1, HAND, history=True)
inputs = cf.parse(HAND.decode(), CP1.decode(), "CP-2G")
operands = cf.base_operands(inputs); named = cpp.named_operands(inputs)
def hist(): return cpp.history(cpp.cp1_tables(CP1.decode()), operands, named=named, forecast_year=inputs.years[0].year, scale=inputs.scale or 1)
def rfy(): return cpp.reported_forecast_years(CP1.decode(), inputs)
CK = tc.build()
def ci(): return cc.cp1_issues(CK)
files = mf(); assert "history" in json.loads(files["calculation.json"])
def timed(f, n=200):
    f(); out=[]
    for _ in range(5):
        t=time.perf_counter()
        for _ in range(n): f()
        out.append((time.perf_counter()-t)/n*1e3)
    q=statistics.quantiles(out,n=4,method="inclusive")
    return f"median {statistics.median(out):.3f} ms IQR {q[2]-q[0]:.3f} raw {[round(x,3) for x in out]}"
def mem(f):
    f(); tracemalloc.start(); tracemalloc.reset_peak(); a=tracemalloc.take_snapshot(); f()
    cur,peak=tracemalloc.get_traced_memory(); b=tracemalloc.take_snapshot(); tracemalloc.stop()
    n=sum(s.count_diff for s in b.compare_to(a,"lineno") if s.count_diff>0)  # surviving
    return cur,peak
def allocs(f):
    f(); tracemalloc.start(); f1=tracemalloc.take_snapshot(); tracemalloc.stop()
def alloc_count(f):
    # count allocation events via sys.setprofile-free approach: sys.getallocatedblocks delta isn't net; use tracemalloc filter total of freed too
    import gc; gc.collect(); f(); gc.collect()
    tracemalloc.start(); before=tracemalloc.get_traced_memory(); 
    tot=[0]
    f(); snap=tracemalloc.take_snapshot(); tracemalloc.stop(); return snap
for name,f in [("model_files(history=True)",mf),("model_files(history=False)",lambda: cf.model_files(CP1,HAND)),("history",hist),("reported_forecast_years",rfy),("cp1_issues",ci)]:
    print(name, timed(f, 50 if "model" in name else 200)); print("  tracemalloc cur/peak", mem(f))
# repeated parse counts
for fn_mod, fn in [(cf,"_tables"),(cpp,"period_tables"),(cpp,"cp1_tables"),(cpp,"_findings"),(cf,"reader_passages"),(cpp,"_locate")]:
    real=getattr(fn_mod,fn); c=[0]
    def w(*a,_r=real,_c=c,**k): _c[0]+=1; return _r(*a,**k)
    setattr(fn_mod,fn,w)
    mf(); print(f"model_files(history=True) calls {fn_mod.__name__}.{fn}: {c[0]}")
    c[0]=0; rfy(); print(f"  reported_forecast_years calls: {c[0]}")
    setattr(fn_mod,fn,real)
# profile
pr=cProfile.Profile(); pr.enable()
for _ in range(50): mf()
pr.disable(); pstats.Stats(pr).sort_stats("cumulative").print_stats(14)
tracemalloc.start(); mf(); s=tracemalloc.take_snapshot(); tracemalloc.stop()
for st in s.statistics("lineno")[:8]: print(st)
