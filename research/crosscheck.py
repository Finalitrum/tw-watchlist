"""獨立驗證：用另一套寫法（pandas rolling）從原始資料重算正序波段的進出場，和 backtest.py 的結果逐筆對帳。

兩邊共用的只有原始資料檔；均線、狀態機、成交規則都各自實作。對不上的交易會全部列出。
用法：python -I research/crosscheck.py [--root .]
"""
import argparse
import gzip
import json
import os
import re
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = re.compile(r"^[1-9]\d{3}$")


def load_frames(root):
    recs = []
    for m in ("twse", "tpex"):
        d = os.path.join(root, "data", "raw", m)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json.gz"):
                continue
            with gzip.open(os.path.join(d, fn), "rt", encoding="utf-8") as f:
                day = json.load(f)
            for r in day["rows"]:
                code, name, o, h, l, c = r[:6]
                if COMMON.match(code) and "-DR" not in name and c is not None and o is not None:
                    recs.append((code, day["date"], o, c))
    df = pd.DataFrame(recs, columns=["code", "date", "open", "close"]).sort_values(["code", "date"])
    return df


def trades_for(g):
    g = g.reset_index(drop=True)
    for n in (20, 50, 100, 200):
        g[f"m{n}"] = g["close"].rolling(n).mean()
    aligned = (g.m20 > g.m50) & (g.m50 > g.m100) & (g.m100 > g.m200)
    entry_ok = aligned & (g.close > g.m20)
    exit_ok = g.close < g.m50
    out, state, pos = [], False, None
    for i in range(len(g)):
        if pd.isna(g.m200[i]):
            continue
        if not state and entry_ok[i]:
            state = True
            if i + 1 < len(g) and g.open[i + 1] <= g.m20[i] * 1.08:
                pos = (g.date[i + 1], g.open[i + 1])
        elif state and exit_ok[i]:
            state = False
            if pos:
                out.append((pos[0], round(pos[1], 4), g.date[i + 1] if i + 1 < len(g) else g.date[i]))
                pos = None
    if pos:
        out.append((pos[0], round(pos[1], 4), g.date.iloc[-1]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, ".."))
    a = ap.parse_args()
    df = load_frames(a.root)
    mine = {}
    for code, g in df.groupby("code"):
        if len(g) >= 201:
            mine[code] = trades_for(g)
    sys.path.insert(0, HERE)
    import backtest
    bars, *_ = backtest.load(a.root)
    theirs = {}
    for code, b in bars.items():
        if len(b) >= 201:
            theirs[code] = [(t["in_date"], round(t["in_px"], 4), t["out_date"]) for t in backtest.signal_trades(code, b) if not t.get("skipped")]
    codes = sorted(set(mine) | set(theirs))
    diff = [(c, mine.get(c), theirs.get(c)) for c in codes if mine.get(c, []) != theirs.get(c, [])]
    n = sum(len(v) for v in mine.values())
    print(json.dumps({"stocks": len(codes), "trades_independent": n,
                      "trades_backtest": sum(len(v) for v in theirs.values()),
                      "mismatched_stocks": len(diff), "examples": diff[:5]}, ensure_ascii=False, indent=1))
    return 0 if not diff else 3


if __name__ == "__main__":
    sys.exit(main())
