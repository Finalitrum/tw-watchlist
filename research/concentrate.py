"""挑得更精？先寫死規則：
變體＝持股 3/5/10 檔 × 品質條件（無／突破當天成交量≥20日均量1.5倍／離50MA≤20%／兩者都要），共 12 組。
2022/10－2026/12 選夏普值最高的一組；它要在 2008－2014 和 2015－2021 兩段沒看過的資料，夏普值都高於現行(10檔、無條件)才採用。
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S, stress2 as T  # noqa

PER = {"設計2022－2026": ("/tmp/rd/repo/research-data/prices.csv.gz", "20221020", "20261224"),
       "驗證2015－2021": ("/tmp/rd/repo/research-data/prices_2013_2021.csv.gz", "20150101", "20211231"),
       "驗證2008－2014": ("/tmp/p0614.csv.gz", "20080101", "20141231")}

def variants(w, f):
    V = w["volume"]; surge = V >= 1.5 * V.rolling(20, min_periods=20).mean()
    near = f["C"] <= f["ma50"] * 1.20
    base = T.entry(f)
    for q, m in [("無", None), ("爆量", surge), ("離50MA≤20%", near), ("爆量＋離50MA≤20%", surge & near)]:
        for sl in (3, 5, 10):
            yield f"{sl}檔｜{q}", (base if m is None else base & m), sl

res = {}
for tag, (path, lo, hi) in PER.items():
    w, b, f, dates = T.setup(path); hi = min(hi, dates[-1]); res[tag] = {}
    ex = T.exitf(f, 50)
    for name, e, sl in variants(w, f):
        st, _ = S.run_event(f, dates, e, -f["ret60"], ex, 0, sl, lo, hi)
        res[tag][name] = {k: st.get(k) for k in ("total", "cagr", "mdd", "sharpe", "trades")}
        print(tag, name, res[tag][name], flush=True)
d = res["設計2022－2026"]; pick = max(d, key=lambda k: d[k]["sharpe"])
res["pick"] = pick
res["採用"] = all(res[t][pick]["sharpe"] > res[t]["10檔｜無"]["sharpe"] for t in ("驗證2015－2021", "驗證2008－2014"))
print("PICK", pick, "ADOPT", res["採用"])
json.dump(res, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=float)
