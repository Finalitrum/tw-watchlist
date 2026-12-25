"""運氣成分：在排序分數加一點雜訊（60日漲幅 ± 約2個百分點），各跑 30 次，看不同持股檔數的結果分散程度。"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S, breakout_design as BD, stress2 as T  # noqa

res = {}
for tag, path, (lo, hi) in [("近4年", "/tmp/rd/repo/research-data/prices.csv.gz", BD.DESIGN),
                            ("2015－2021", "/tmp/rd/repo/research-data/prices_2013_2021.csv.gz", BD.HOLDOUT)]:
    w, b, f, dates = T.setup(path); hi = min(hi, dates[-1]); res[tag] = {"0050": T.b0050(b, dates, lo, hi)}
    rng = np.random.default_rng(11)
    for slots in (10, 15, 20, 30):
        tot, mdd = [], []
        for _ in range(30):
            sc = -f["ret60"] + pd.DataFrame(rng.normal(0, 0.02, f["C"].shape), index=f["C"].index, columns=f["C"].columns)
            st, _ = T.run(f, dates, lo, hi, slots=slots, score=sc); tot.append(st["total"]); mdd.append(st["mdd"])
        q = lambda x, p: float(np.percentile(x, p))  # noqa
        res[tag][f"{slots}檔"] = {"報酬p10": q(tot, 10), "報酬中位": q(tot, 50), "報酬p90": q(tot, 90),
                                 "回撤中位": q(mdd, 50), "回撤最差": float(min(mdd)),
                                 "贏0050比例": round(float(np.mean([t > res[tag]["0050"]["total"] for t in tot])) * 100)}
        print(tag, slots, res[tag][f"{slots}檔"], flush=True)
json.dump(res, open(sys.argv[1], "w"), ensure_ascii=False, indent=1, default=float)
