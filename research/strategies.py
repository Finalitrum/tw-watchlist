"""策略搜尋：前半段（選擇期）挑策略與參數，後半段（驗證期）只跑一次。

資料：research-data/prices.csv.gz（Yahoo 五年日線；mismatch=1 的股票排除）。
共同規則：訊號用收盤，隔天開盤成交；買 0.1425%、賣 0.1425%＋證交稅 0.3%；只做多，不融資。
注意：Yahoo 只有現存上市櫃股票（存活者偏差），所有策略都偏樂觀；股價不含股息（對策略偏保守），0050 基準用含息價。
"""
import argparse
import itertools
import json
import math
import os

import numpy as np
import pandas as pd

BUY, SELL = 0.001425, 0.001425 + 0.003
IS_START, IS_END, OOS_START = "20221020", "20240930", "20241001"


def load(path):
    df = pd.read_csv(path, dtype={"code": str, "date": str})
    bench = {c: df[df.code == c].set_index("date").sort_index() for c in ("TAIEX", "0050")}
    df = df[(df.mismatch == 0) & ~df.code.isin(["TAIEX", "0050"]) & df.code.str.match(r"^[1-9]\d{3}$")]
    w = {k: df.pivot(index="date", columns="code", values=k).sort_index() for k in ("open", "high", "low", "close", "adjclose", "volume")}
    # 0) 壞日期：當天有資料的股票不到前後中位數一半（例如 Yahoo 只回 2 檔的 20250801），整天刪掉，
    #    否則移動平均會因一列缺值而空白好幾個月
    cov = w["close"].notna().sum(axis=1)
    good = cov >= 0.5 * cov.rolling(21, center=True, min_periods=1).median()
    w = {k: v[good] for k, v in w.items()}
    # 1) 壞資料：上市第6天之後單日漲跌超過 ±45%（台股漲跌幅限制 10%）視為 Yahoo 錯誤報價，整檔排除
    raw = w["close"]
    r = raw.pct_change(fill_method=None)
    age = raw.notna().cumsum()
    bad = ((r.abs() > 0.45) & (age > 5)).any()
    keep = bad[~bad].index
    w = {k: v[keep] for k, v in w.items()}
    # 2) 除權息還原：用 adjclose/close 比例調整開高低收，報酬含股息（和 0050 含息比才公平）
    fac = w["adjclose"] / w["close"]
    w["rawclose"] = w["close"]
    for k in ("open", "high", "low", "close"):
        w[k] = w[k] * fac
    w["dropped_bad"] = list(bad[bad].index)
    return w, bench


def feats(w):
    C, V = w["close"], w["volume"]
    f = {"C": C, "O": w["open"], "M": C.ffill()}
    C = f["M"].where(C.bfill().notna())  # 停牌日沿用前收盤算指標，上市前保持空白
    for n in (5, 20, 50, 100, 200):
        f[f"ma{n}"] = C.rolling(n, min_periods=n).mean()
    f["val20"] = (w["rawclose"] * V).rolling(20, min_periods=20).mean()
    f["ret60"] = C / C.shift(60) - 1
    f["ret120s5"] = C.shift(5) / C.shift(125) - 1
    f["hi250"] = C.rolling(250, min_periods=250).max()
    d = C.diff()
    up, dn = d.clip(lower=0), (-d).clip(lower=0)
    rs = up.ewm(alpha=1 / 2, adjust=False).mean() / dn.ewm(alpha=1 / 2, adjust=False).mean()
    f["rsi2"] = 100 - 100 / (1 + rs)
    f["liq"] = f["val20"] >= 1e8
    return f


def mkt_ok(bench, dates):
    t = bench["TAIEX"]["close"].reindex(dates).ffill()
    return (t > t.rolling(200, min_periods=200).mean()).fillna(False)


def stats(eq):
    eq = eq.dropna()
    if len(eq) < 20:
        return {}
    r = eq.pct_change().dropna()
    yrs = len(eq) / 245
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    mdd = (eq / eq.cummax() - 1).min()
    sharpe = r.mean() / r.std() * math.sqrt(245) if r.std() > 0 else 0
    return {"total": round((eq.iloc[-1] / eq.iloc[0] - 1) * 100, 1), "cagr": round(cagr * 100, 1),
            "mdd": round(mdd * 100, 1), "sharpe": round(sharpe, 2)}


def run_event(f, dates, entry, score, exit_fn, max_hold, slots, start, end):
    """事件型：entry/score 為 DataFrame；exit_fn(i, code, held_days) 回傳是否出場（用當日收盤判斷）。"""
    O, C = f["O"], f["C"]
    Mv = f["M"].values
    di = {d: i for i, d in enumerate(dates)}
    s, e = di[next(d for d in dates if d >= start)], di[[d for d in dates if d <= end][-1]]
    cash, held, curve, trades = 1.0, {}, [], []
    pending_buy, pending_sell = [], []
    Ov, Cv = O.values, C.values
    cols = {c: j for j, c in enumerate(C.columns)}
    E, S = entry.values, score.values
    for i in range(s, e + 1):
        for code in pending_sell:        # 開盤賣
            h = held.pop(code)
            px = Ov[i, cols[code]]
            if not px == px:
                px = Mv[i - 1, cols[code]]
            cash += h["sh"] * px * (1 - SELL)
            trades.append(px * (1 - SELL) / (h["px"] * (1 + BUY)) - 1)
        pending_sell = []
        eq_prev = cash + sum(h["sh"] * Mv[i - 1, cols[c]] for c, h in held.items())
        for code in pending_buy:         # 開盤買
            if len(held) >= slots:
                break
            px = Ov[i, cols[code]]
            if not (px == px and px > 0):
                continue
            alloc = min(cash, eq_prev / slots)
            if alloc <= 1e-9:
                break
            held[code] = {"sh": alloc / (px * (1 + BUY)), "px": px, "i": i}
            cash -= alloc
        pending_buy = []
        mark = {c: Mv[i, cols[c]] for c, h in held.items()}
        curve.append(cash + sum(h["sh"] * mark[c] for c, h in held.items()))
        if i == e:
            break
        for code, h in held.items():     # 收盤判斷出場
            days = i - h["i"] + 1
            if exit_fn(i, cols[code], days) or (max_hold and days >= max_hold):
                pending_sell.append(code)
        free = slots - len(held) + len(pending_sell)
        if free > 0:
            row = E[i]
            idx = np.where(row == True)[0]  # noqa: E712
            idx = [j for j in idx if C.columns[j] not in held]
            idx.sort(key=lambda j: -(S[i, j] if S[i, j] == S[i, j] else -1e18))
            pending_buy = [C.columns[j] for j in idx[:free]]
    eq = pd.Series(curve, index=dates[s:s + len(curve)])
    out = stats(eq)
    if trades:
        out.update(trades=len(trades), win=round(np.mean([t > 0 for t in trades]) * 100, 1), avg=round(np.mean(trades) * 100, 2))
    return out, eq


def run_rotation(f, dates, score, eligible, every, topk, start, end, gate=None):
    O, C = f["O"].values, f["M"].values  # C = 最後有效收盤（停牌日沿用），避免把缺資料當成歸零
    di = {d: i for i, d in enumerate(dates)}
    s, e = di[next(d for d in dates if d >= start)], di[[d for d in dates if d <= end][-1]]
    cash, held, curve, target, ntr, last_reb = 1.0, {}, [], None, 0, None
    Sv, Ev = score.values, eligible.values
    for i in range(s, e + 1):
        if target is not None:
            for j in [j for j in held if j not in target]:
                px = O[i, j] if O[i, j] == O[i, j] else C[i - 1, j]
                cash += held.pop(j) * px * (1 - SELL)
                ntr += 1
            eq = cash + sum(sh * (C[i - 1, j] if C[i - 1, j] == C[i - 1, j] else 0) for j, sh in held.items())
            new = [j for j in target if j not in held]
            for j in new:
                px = O[i, j]
                if not (px == px and px > 0):
                    continue
                alloc = min(cash, eq / topk)
                if alloc <= 1e-9:
                    break
                held[j] = alloc / (px * (1 + BUY))
                cash -= alloc
            target = None
        curve.append(cash + sum(sh * (C[i, j] if C[i, j] == C[i, j] else 0) for j, sh in held.items()))
        if i == e:
            break
        if last_reb is None or i - last_reb >= every:
            last_reb = i
            if gate is not None and not gate.iloc[i]:
                target = set()
            else:
                row = np.where(Ev[i] == True, Sv[i], np.nan)  # noqa: E712
                order = [j for j in np.argsort(-np.nan_to_num(row, nan=-1e18)) if row[j] == row[j]][:topk]
                target = set(order)
    eq = pd.Series(curve, index=dates[s:s + len(curve)])
    out = stats(eq)
    out["sells"] = ntr
    return out, eq


def candidates(f, gate):
    C = f["C"]
    al = (f["ma20"] > f["ma50"]) & (f["ma50"] > f["ma100"]) & (f["ma100"] > f["ma200"])
    ma_entry = al & (C > f["ma20"]) & ~(al & (C > f["ma20"])).shift(1, fill_value=False)
    brk = f["liq"] & (C >= f["hi250"]) & (C > f["ma50"])
    pull = {t: f["liq"] & (C > f["ma200"]) & (f["rsi2"] < t) for t in (5, 10)}
    Cv, m20, m50, m5 = C.values, f["ma20"].values, f["ma50"].values, f["ma5"].values
    exits = {"跌破20MA": lambda i, j, d: Cv[i, j] < m20[i, j], "跌破50MA": lambda i, j, d: Cv[i, j] < m50[i, j],
             "站上5MA": lambda i, j, d: Cv[i, j] > m5[i, j], "只看天數": lambda i, j, d: False}
    G = gate.values[:, None]
    out = []
    for ex, hold in [("跌破50MA", 0), ("跌破20MA", 0), ("只看天數", 20)]:
        out.append(("event", f"均線正序｜出場{ex}{'' if not hold else hold}", dict(entry=ma_entry, score=f["val20"], exit_fn=exits[ex], max_hold=hold)))
    for g in (False, True):
        gate_df = (lambda x: x & G) if g else (lambda x: x)
        tag = "＋大盤在200MA上" if g else ""
        for ex, hold in [("跌破20MA", 0), ("跌破50MA", 0), ("只看天數", 20), ("只看天數", 40)]:
            out.append(("event", f"創一年新高突破｜{ex}{hold or ''}{tag}", dict(entry=gate_df(brk), score=f["ret60"], exit_fn=exits[ex], max_hold=hold)))
        for t in (5, 10):
            for ex, hold in [("站上5MA", 10), ("只看天數", 5)]:
                out.append(("event", f"多頭拉回RSI2<{t}｜{ex}{tag}", dict(entry=gate_df(pull[t]), score=-f["rsi2"], exit_fn=exits[ex], max_hold=hold)))
        for every, topk, sc in itertools.product((10, 20), (10, 20), ("ret120s5", "ret60")):
            elig = f["liq"] & (C > f["ma200"])
            out.append(("rot", f"動能輪動｜每{every}天換股｜前{topk}名｜{'120日(扣5日)' if sc == 'ret120s5' else '60日'}漲幅{tag}",
                        dict(score=f[sc], eligible=elig, every=every, topk=topk, gate=gate if g else None)))
    return out


def bench_stats(bench, dates, start, end):
    d = [x for x in dates if start <= x <= end]
    t = bench["TAIEX"]["close"].reindex(d).ffill()
    e = bench["0050"]["adjclose"].reindex(d).ffill()
    return {"加權指數(價格)": stats(t), "0050(含息)": stats(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="/tmp/strategy_search.json")
    ap.add_argument("--slots", type=int, default=10)
    ap.add_argument("--reveal", action="store_true", help="選定後才加：跑驗證期")
    a = ap.parse_args()
    w, bench = load(a.data)
    f = feats(w)
    dates = list(f["C"].index)
    gate = mkt_ok(bench, dates)
    res = {"universe": int(f["C"].shape[1]), "dates": [dates[0], dates[-1]],
           "is": [IS_START, IS_END], "oos": [OOS_START, dates[-1]],
           "bench_is": bench_stats(bench, dates, IS_START, IS_END), "rows": []}
    for kind, name, kw in candidates(f, gate):
        if kind == "event":
            st, _ = run_event(f, dates, kw["entry"], kw["score"], kw["exit_fn"], kw["max_hold"], a.slots, IS_START, IS_END)
        else:
            st, _ = run_rotation(f, dates, kw["score"], kw["eligible"], kw["every"], kw["topk"], IS_START, IS_END, kw["gate"])
        res["rows"].append({"name": name, "is": st})
        print(name, st, flush=True)
    if a.reveal:
        res["bench_oos"] = bench_stats(bench, dates, OOS_START, dates[-1])
        for row, (kind, name, kw) in zip(res["rows"], candidates(f, gate)):
            if kind == "event":
                st, _ = run_event(f, dates, kw["entry"], kw["score"], kw["exit_fn"], kw["max_hold"], a.slots, OOS_START, dates[-1])
            else:
                st, _ = run_rotation(f, dates, kw["score"], kw["eligible"], kw["every"], kw["topk"], OOS_START, dates[-1], kw["gate"])
            row["oos"] = st
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
