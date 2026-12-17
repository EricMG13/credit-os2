import json, statistics as st, sys
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f) if l.startswith("{")]
def q(v):
    v = sorted(v); n = len(v)
    return st.median(v), (v[(3*n)//4] - v[n//4]) if n > 3 else 0
for rev in dict.fromkeys(r["rev"] for r in rows):
    for phase in ("cold", "warm"):
        p = [r for r in rows if r["rev"] == rev and r["phase"] == phase]
        ms = q([r["ms"] for r in p if r["mode"] == "plain"])
        rss = q([r["peak_rss_kib"] for r in p if r["mode"] == "plain"])
        tr = q([r["traced_peak_bytes"] / 1024 for r in p if r["mode"] == "traced"])
        print(f"{rev:10} {phase:4} ms med {ms[0]:9.2f} iqr {ms[1]:7.2f} | rss KiB med {rss[0]:9.0f} iqr {rss[1]:6.0f} | traced KiB med {tr[0]:10.1f} iqr {tr[1]:7.1f} | n={len(p)//2}")
