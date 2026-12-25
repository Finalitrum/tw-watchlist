"""突破新高策略（跌破50MA、10檔、60日漲幅小的先）第二批壓力測試：不改選定的策略，只看結果穩不穩。
1) 起始日：每 3 個月換一個起點跑到期末，和同窗口 0050(含息) 比
2) 參數鄰近值：檔數 5/8/12/15/20、出場均線 40/60、成交值門檻 0.5億/2億
3) 隨機挑股：同一天訊號太多時隨機選（30 次），看「漲幅小的先」是不是運氣
"""
import json, sys, os
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S, breakout_design as BD  # noqa

def setup(path):
    w, b = S.load(path); f = S.feats(w); dates = list(f["C"].index)
    return w, b, f, dates

def entry(f, liq=1e8):
    C = f["C"]; return (f["val20"] >= liq) & (C >= f["hi250"]) & (C > f["ma50"])

def exitf(f, n=50):
    C = f["C"]; ma = C.ffill().rolling(n, min_periods=n).mean().values; Cv = C.values
    return lambda i, j, d: Cv[i, j] < ma[i, j]

def run(f, dates, lo, hi, slots=10, liq=1e8, ma=50, score=None):
    sc = -f["ret60"] if score is None else score
    st, eq = S.run_event(f, dates, entry(f, liq), sc, exitf(f, ma), 0, slots, lo, hi)
    return st, eq

def b0050(b, dates, lo, hi):
    e = b["0050"]["adjclose"].reindex([d for d in dates if lo <= d <= hi]).ffill()
    return S.stats(e)

def main(out):
    res = {}
    for tag, path, (lo, hi) in [("近4年(設計期)", "/tmp/rd/repo/research-data/prices.csv.gz", BD.DESIGN),
                                ("2015－2021(重考期)", "/tmp/rd/repo/research-data/prices_2013_2021.csv.gz", BD.HOLDOUT)]:
        w, b, f, dates = setup(path); hi = min(hi, dates[-1]); r = {}
        # 1 起始日
        _, eq = run(f, dates, lo, hi)
        starts = [d for d in eq.index][::61]
        rows = []
        for s0 in starts:
            if len([d for d in eq.index if d >= s0]) < 245:
                continue
            st, _ = run(f, dates, s0, hi); bb = b0050(b, dates, s0, hi)
            rows.append({"start": s0, "策略": st["total"], "0050": bb["total"], "策略回撤": st["mdd"], "0050回撤": bb["mdd"]})
            print(tag, rows[-1], flush=True)
        r["起始日"] = {"rows": rows, "贏0050比例": round(np.mean([x["策略"] > x["0050"] for x in rows]) * 100, 0)}
        # 2 參數鄰近值
        nb = {}
        for k, kw in [("5檔", dict(slots=5)), ("8檔", dict(slots=8)), ("12檔", dict(slots=12)), ("15檔", dict(slots=15)), ("20檔", dict(slots=20)),
                      ("出場40MA", dict(ma=40)), ("出場60MA", dict(ma=60)), ("門檻0.5億", dict(liq=5e7)), ("門檻2億", dict(liq=2e8))]:
            st, _ = run(f, dates, lo, hi, **kw); nb[k] = {x: st.get(x) for x in ("total", "cagr", "mdd", "sharpe", "trades")}
            print(tag, k, nb[k], flush=True)
        r["參數鄰近值"] = nb; r["0050"] = b0050(b, dates, lo, hi)
        # 3 隨機挑股
        rng = np.random.default_rng(7); tots = []
        for _ in range(30):
            sc = pd.DataFrame(rng.random(f["C"].shape), index=f["C"].index, columns=f["C"].columns)
            st, _ = run(f, dates, lo, hi, score=sc); tots.append(st["total"])
        r["隨機挑股"] = {"中位數": float(np.median(tots)), "最差": float(min(tots)), "最好": float(max(tots)),
                     "贏0050次數": int(sum(t > r["0050"]["total"] for t in tots)), "次數": 30}
        print(tag, r["隨機挑股"], flush=True)
        res[tag] = r
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=1, default=float)

if __name__ == "__main__":
    main(sys.argv[1])
