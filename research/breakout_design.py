"""突破一年新高：調組合建法（出場、檔數、排序、大盤濾網），設計期挑一組，舊資料期只驗一次。

設計期：2022/10/20－2026/12/24（前面所有研究都用過的資料）
重考期：2015/01/01－2021/12/31（從沒用過；Yahoo 2013/6 起抓，前 1.5 年當指標暖身）
挑法（先寫死）：72 組裡設計期夏普值最高的一組；若它的夏普值不高於同期 0050，就判定沒有可用策略。
"""
import argparse
import itertools
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S  # noqa: E402

DESIGN = ("20221020", "20261224")
HOLDOUT = ("20150101", "20211231")


def variants(f, gate):
    C = f["C"]
    r = f["M"].pct_change(fill_method=None)
    vol = r.rolling(250, min_periods=200).std()
    brk = f["liq"] & (C >= f["hi250"]) & (C > f["ma50"])
    Cv, m50 = C.values, f["ma50"].values
    exits = {"持有20天": (lambda i, j, d: False, 20), "持有40天": (lambda i, j, d: False, 40),
             "跌破50MA": (lambda i, j, d: Cv[i, j] < m50[i, j], 0)}
    ranks = {"60日漲幅大的先": f["ret60"], "60日漲幅小的先": -f["ret60"], "成交值大的先": f["val20"], "波動小的先": -vol}
    G = gate.values[:, None]
    for (en, (fn, h)), slots, (rn, sc), g in itertools.product(exits.items(), (10, 20, 30), ranks.items(), (False, True)):
        yield f"{en}｜{slots}檔｜{rn}{'｜大盤200MA上才買' if g else ''}", dict(entry=brk & G if g else brk, score=sc, exit_fn=fn, max_hold=h, slots=slots)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--phase", choices=["design", "holdout"], required=True)
    ap.add_argument("--pick", default=None, help="holdout 時：設計期選中的名稱")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    w, bench = S.load(a.data)
    f = S.feats(w)
    dates = list(f["C"].index)
    gate = S.mkt_ok(bench, dates)
    lo, hi = DESIGN if a.phase == "design" else HOLDOUT
    hi = min(hi, dates[-1])
    res = {"phase": a.phase, "period": [lo, hi], "universe": int(f["C"].shape[1]),
           "dropped_bad": len(w["dropped_bad"]), "bench": S.bench_stats(bench, dates, lo, hi), "rows": []}
    for name, kw in variants(f, gate):
        if a.phase == "holdout" and a.pick and name != a.pick:
            continue
        st, eq = S.run_event(f, dates, kw["entry"], kw["score"], kw["exit_fn"], kw["max_hold"], kw["slots"], lo, hi)
        if a.phase == "holdout":
            yrs = {}
            for y in sorted({d[:4] for d in eq.index}):
                e = eq[[d for d in eq.index if d[:4] == y]]
                yrs[y] = round((e.iloc[-1] / e.iloc[0] - 1) * 100, 1)
            st["yearly"] = yrs
            b = bench["0050"]["adjclose"].reindex([d for d in dates if lo <= d <= hi]).ffill()
            st["0050_yearly"] = {y: round((b[[d for d in b.index if d[:4] == y]].iloc[-1] / b[[d for d in b.index if d[:4] == y]].iloc[0] - 1) * 100, 1) for y in yrs}
        res["rows"].append({"name": name, **st})
        print(name, st, flush=True)
    if a.phase == "design":
        best = max(res["rows"], key=lambda r: r.get("sharpe", -9))
        res["pick"] = best["name"]
        res["beats_0050"] = best.get("sharpe", -9) > res["bench"]["0050(含息)"]["sharpe"]
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
