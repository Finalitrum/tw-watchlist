"""滑價攻擊測試：開盤成交價每邊再差 0.5%／1%（突破股開盤常跳空，實際買不到開盤價），看兩段驗證資料還贏不贏大盤。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S, stress2 as T  # noqa
PER = {"2015－2021": ("/tmp/rd/repo/research-data/prices_2013_2021.csv.gz", "20150101", "20211231"),
       "2008－2014": ("/tmp/p0614.csv.gz", "20080101", "20141231"),
       "2022－2026(挑策略用)": ("/tmp/rd/repo/research-data/prices.csv.gz", "20221020", "20261224")}
res = {}
for tag, (path, lo, hi) in PER.items():
    w, b, f, dates = T.setup(path); hi = min(hi, dates[-1]); res[tag] = {}
    for slip in (0, 0.005, 0.01):
        S.BUY, S.SELL = 0.001425 + slip, 0.001425 + 0.003 + slip
        st, _ = T.run(f, dates, lo, hi)
        res[tag][f"滑價每邊{slip*100:.1f}%"] = {k: st.get(k) for k in ("total", "cagr", "mdd", "sharpe")}
        print(tag, slip, res[tag][f"滑價每邊{slip*100:.1f}%"], flush=True)
    S.BUY, S.SELL = 0.001425, 0.001425 + 0.003
json.dump(res, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=float)
