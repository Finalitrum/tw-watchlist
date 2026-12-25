"""減碼規則（先寫死採用標準：三段資料夏普值都比原策略高才採用）：
A：加權指數收盤 < 200MA 時不買新股（持股照原規則出場）
B：單檔收盤比買價跌 15% 以上，隔天開盤停損
A+B：兩個都用
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S, stress2 as T  # noqa

PERIODS = [("2008－2014", "/tmp/p0614.csv.gz", "20080101", "20141231"),
           ("2015－2021", "/tmp/rd/repo/research-data/prices_2013_2021.csv.gz", "20150101", "20211231"),
           ("2022－2026(挑策略用)", "/tmp/rd/repo/research-data/prices.csv.gz", "20221020", "20261224")]

def run(f, b, dates, lo, hi, gate=False, stop=None):
    C = f["C"]; e = T.entry(f)
    if gate:
        e = e & S.mkt_ok(b, dates).values[:, None]
    ma = C.ffill().rolling(50, min_periods=50).mean().values; Cv = C.values; O = f["O"].values
    if stop is None:
        ex = lambda i, j, d: Cv[i, j] < ma[i, j]  # noqa
    else:
        # run_event 不傳買價，用持有天數 d 回推買進日的開盤價
        ex = lambda i, j, d: Cv[i, j] < ma[i, j] or Cv[i, j] < O[i - d + 1, j] * (1 - stop)  # noqa
    st, _ = S.run_event(f, dates, e, -f["ret60"], ex, 0, 10, lo, hi)
    return {k: st.get(k) for k in ("total", "cagr", "mdd", "sharpe", "trades")}

res = {}
for tag, path, lo, hi in PERIODS:
    w, b, f, dates = T.setup(path); hi = min(hi, dates[-1]); r = {}
    for name, kw in [("原策略", {}), ("A大盤濾網", {"gate": True}), ("B停損15%", {"stop": 0.15}), ("A+B", {"gate": True, "stop": 0.15})]:
        r[name] = run(f, b, dates, lo, hi, **kw); print(tag, name, r[name], flush=True)
    res[tag] = r
res["採用"] = {n: all(res[t][n]["sharpe"] > res[t]["原策略"]["sharpe"] for t, *_ in PERIODS) for n in ("A大盤濾網", "B停損15%", "A+B")}
print(res["採用"])
json.dump(res, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=float)
