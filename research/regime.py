"""依股性分類配策略：每天用過去資料把股票分 4 類，每類在選擇期挑一個策略，驗證期只跑一次。

分類（每天、只用當天以前的資料、只在成交值≥1億的股票裡比）：
  波動：過去 250 日年化波動，高於當天中位數＝高波動
  走勢：過去 120 日效率比 |漲跌| ÷ 每日漲跌絕對值總和，高於中位數＝趨勢型，低於＝震盪型
挑法：每類 × 每個策略，在選擇期把所有訊號當成獨立交易算（扣成本），交易數≥40 且平均報酬>0，
      取 t 值最高的；都不合格的類別不交易。
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategies as S  # noqa: E402

CLASSES = ["高波動趨勢", "高波動震盪", "低波動趨勢", "低波動震盪"]
MIN_TRADES = 40


def features(f):
    M = f["M"]
    r = M.pct_change(fill_method=None)
    vol = r.rolling(250, min_periods=200).std() * math.sqrt(245)
    er = (M - M.shift(120)).abs() / M.diff().abs().rolling(120, min_periods=120).sum()
    liq = f["liq"] & vol.notna() & er.notna()
    vmed = vol.where(liq).median(axis=1)
    emed = er.where(liq).median(axis=1)
    hv = vol.gt(vmed, axis=0)
    tr = er.gt(emed, axis=0)
    cls = np.full(M.shape, -1, dtype=np.int8)
    cls[(liq & hv & tr).values] = 0
    cls[(liq & hv & ~tr).values] = 1
    cls[(liq & ~hv & tr).values] = 2
    cls[(liq & ~hv & ~tr).values] = 3
    return cls


def menu(f):
    C = f["C"]
    std20 = C.rolling(20, min_periods=20).std()
    hi120 = C.rolling(120, min_periods=120).max()
    al = (f["ma20"] > f["ma50"]) & (f["ma50"] > f["ma100"]) & (f["ma100"] > f["ma200"])
    ma_e = al & (C > f["ma20"])
    ma_e = ma_e & ~ma_e.shift(1, fill_value=False)
    brk = (C >= f["hi250"]) & (C > f["ma50"])
    rsi = (f["rsi2"] < 10) & (C > f["ma200"])
    low_band = C < f["ma20"] - 2 * std20
    ret5 = C / C.shift(5) - 1
    no = pd.DataFrame(False, index=C.index, columns=C.columns)
    m = [
        ("突破一年新高｜跌破50MA出場", brk, C < f["ma50"], 0),
        ("突破一年新高｜持有20天", brk, no, 20),
        ("突破一年新高｜持有40天", brk, no, 40),
        ("突破半年新高｜跌破20MA出場", (C >= hi120) & (C > f["ma20"]), C < f["ma20"], 0),
        ("均線正序｜跌破50MA出場", ma_e, C < f["ma50"], 0),
        ("均線正序｜跌破20MA出場", ma_e, C < f["ma20"], 0),
        ("多頭短線超跌RSI2<10｜站上5MA出場", rsi, C > f["ma5"], 10),
        ("多頭短線超跌RSI2<10｜持有5天", rsi, no, 5),
        ("多頭跌破布林下緣｜回到20MA出場", low_band & (C > f["ma200"]), C > f["ma20"], 15),
        ("跌破布林下緣｜回到20MA出場", low_band, C > f["ma20"], 15),
        ("5天跌超過10%且在100MA上｜持有5天", (ret5 < -0.10) & (C > f["ma100"]), no, 5),
    ]
    return [(n, e.fillna(False).values, x.fillna(False).values, h) for n, e, x, h in m]


def trades_of(E, X, H, O, M, s, e):
    """每檔股票獨立：訊號隔天開盤買；出場條件成立或滿 H 天，隔天開盤賣。回傳 (訊號日, 股票, 報酬, 持有天數)。"""
    out = []
    T, N = E.shape
    for j in range(N):
        ent = np.where(E[s:e + 1, j])[0] + s
        if len(ent) == 0:
            continue
        xs = np.where(X[:, j])[0]
        busy_until = -1
        for i in ent:
            if i <= busy_until or i + 1 >= T:
                continue
            bp = O[i + 1, j]
            if not (bp == bp and bp > 0):
                continue
            k = np.searchsorted(xs, i + 1)
            t = xs[k] if k < len(xs) else T
            if H:
                t = min(t, i + H)
            if t + 1 >= T:
                continue
            sp = O[t + 1, j]
            if not sp == sp:
                sp = M[t, j]
            out.append((i, j, sp * (1 - S.SELL) / (bp * (1 + S.BUY)) - 1, t - i))
            busy_until = t
    return out


def tstat(x):
    x = np.asarray(x)
    if len(x) < 2 or x.std() == 0:
        return 0.0
    return float(x.mean() / x.std() * math.sqrt(len(x)))


def choose(trades_by_strat, cls, names):
    table, pick = {}, {}
    for k, cname in enumerate(CLASSES):
        best = None
        for sid, tr in enumerate(trades_by_strat):
            r = [t[2] for t in tr if cls[t[0], t[1]] == k]
            d = [t[3] for t in tr if cls[t[0], t[1]] == k]
            row = {"n": len(r), "avg": round(float(np.mean(r)) * 100, 2) if r else None,
                   "win": round(float(np.mean([x > 0 for x in r])) * 100, 1) if r else None,
                   "days": round(float(np.mean(d)), 1) if d else None, "t": round(tstat(r), 2)}
            table[f"{cname}｜{names[sid]}"] = row
            if len(r) >= MIN_TRADES and np.mean(r) > 0 and (best is None or row["t"] > best[1]):
                best = (sid, row["t"])
        pick[k] = best[0] if best else None
    return pick, table


def run_multi(f, dates, entry_id, score, exits, slots, start, end):
    O, Mv = f["O"].values, f["M"].values
    cols = list(f["C"].columns)
    di = {d: i for i, d in enumerate(dates)}
    s, e = di[next(d for d in dates if d >= start)], di[[d for d in dates if d <= end][-1]]
    cash, held, curve, trades = 1.0, {}, [], []
    pb, ps = [], []
    for i in range(s, e + 1):
        for j in ps:
            h = held.pop(j)
            px = O[i, j] if O[i, j] == O[i, j] else Mv[i - 1, j]
            cash += h["sh"] * px * (1 - S.SELL)
            trades.append((px * (1 - S.SELL) / (h["px"] * (1 + S.BUY)) - 1, h["sid"]))
        ps = []
        eqp = cash + sum(h["sh"] * Mv[i - 1, j] for j, h in held.items())
        for j, sid in pb:
            if len(held) >= slots:
                break
            px = O[i, j]
            if not (px == px and px > 0):
                continue
            alloc = min(cash, eqp / slots)
            if alloc <= 1e-9:
                break
            held[j] = {"sh": alloc / (px * (1 + S.BUY)), "px": px, "i": i, "sid": sid}
            cash -= alloc
        pb = []
        curve.append(cash + sum(h["sh"] * Mv[i, j] for j, h in held.items()))
        if i == e:
            break
        for j, h in held.items():
            X, H = exits[h["sid"]]
            if X[i, j] or (H and i - h["i"] + 1 >= H):
                ps.append(j)
        free = slots - len(held) + len(ps)
        if free > 0:
            idx = [j for j in np.where(entry_id[i] >= 0)[0] if j not in held]
            idx.sort(key=lambda j: -score[i, j])
            pb = [(j, int(entry_id[i, j])) for j in idx[:free]]
    eq = pd.Series(curve, index=dates[s:s + len(curve)])
    out = S.stats(eq)
    if trades:
        r = [t[0] for t in trades]
        out.update(trades=len(r), win=round(float(np.mean([x > 0 for x in r])) * 100, 1), avg=round(float(np.mean(r)) * 100, 2))
    return out, eq


def build_entries(pick, cls, mn, val20, tstats):
    T, N = cls.shape
    entry_id = np.full((T, N), -1, dtype=np.int16)
    score = np.zeros((T, N))
    for k, sid in pick.items():
        if sid is None:
            continue
        m = (cls == k) & mn[sid][1]
        entry_id[m] = sid
        score[m] = tstats[k] * 1e3 + np.log1p(np.nan_to_num(val20[m]))
    return entry_id, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="/tmp/regime.json")
    ap.add_argument("--slots", type=int, default=10)
    ap.add_argument("--reveal", action="store_true")
    a = ap.parse_args()
    w, bench = S.load(a.data)
    f = S.feats(w)
    dates = list(f["C"].index)
    di = {d: i for i, d in enumerate(dates)}
    cls = features(f)
    mn = menu(f)
    names = [m[0] for m in mn]
    O, M = f["O"].values, f["M"].values
    val20 = f["val20"].values
    idx = lambda d, after=True: di[next(x for x in dates if x >= d)] if after else di[[x for x in dates if x <= d][-1]]  # noqa: E731
    is_s, is_e = idx(S.IS_START), idx(S.IS_END, False)
    mid = idx("20231001")
    res = {"classes": CLASSES, "menu": names, "bench_is": S.bench_stats(bench, dates, S.IS_START, S.IS_END)}
    # 選擇期：每類挑策略
    tr_is = [trades_of(E, X, H, O, M, is_s, is_e) for _, E, X, H in mn]
    pick, table = choose(tr_is, cls, names)
    res["pick"] = {CLASSES[k]: (names[v] if v is not None else None) for k, v in pick.items()}
    res["table_is"] = table
    tst = {k: (table[f"{CLASSES[k]}｜{names[v]}"]["t"] if v is not None else 0) for k, v in pick.items()}
    # 選擇期內部再切：前一年挑、後一年看，檢查分類配法穩不穩
    trA = [[t for t in tr if t[0] < mid] for tr in tr_is]
    trB = [[t for t in tr if t[0] >= mid] for tr in tr_is]
    pA, _ = choose(trA, cls, names)
    _, tabB = choose(trB, cls, names)
    res["nested"] = {CLASSES[k]: {"前一年挑": names[v] if v is not None else None,
                                  "後一年成績": tabB.get(f"{CLASSES[k]}｜{names[v]}") if v is not None else None}
                     for k, v in pA.items()}
    eid, score = build_entries(pick, cls, mn, val20, tst)
    exits = [(m[2], m[3]) for m in mn]
    res["portfolio_is"], _ = run_multi(f, dates, eid, score, exits, a.slots, S.IS_START, S.IS_END)
    print(json.dumps({k: res[k] for k in ("pick", "nested", "portfolio_is", "bench_is")}, ensure_ascii=False, indent=1))
    if a.reveal:
        res["bench_oos"] = S.bench_stats(bench, dates, S.OOS_START, dates[-1])
        res["portfolio_oos"], _ = run_multi(f, dates, eid, score, exits, a.slots, S.OOS_START, dates[-1])
        tr_oos = [trades_of(E, X, H, O, M, idx(S.OOS_START), len(dates) - 1) for _, E, X, H in mn]
        _, tab_oos = choose(tr_oos, cls, names)
        res["picked_trades_oos"] = {CLASSES[k]: tab_oos[f"{CLASSES[k]}｜{names[v]}"] for k, v in pick.items() if v is not None}
        res["table_oos"] = tab_oos
        print(json.dumps({k: res[k] for k in ("portfolio_oos", "bench_oos", "picked_trades_oos")}, ensure_ascii=False, indent=1))
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
