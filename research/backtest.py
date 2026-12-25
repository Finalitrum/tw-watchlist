"""正序波段策略回測：訊號收盤確認、隔天開盤成交、扣台股交易成本。

用法：python -I research/backtest.py [--slots 10] [--out research/results]
資料來源：data/raw/{twse,tpex}/YYYYMMDD.json.gz（與每日排程同一份，只讀不改）。

成交規則（與規格 v2 一致）：
- 進場訊號日 t（空手→符合正序且收盤>20MA）→ t+1 開盤買；開盤 > t 日 20MA×1.08 就跳過。
  跳過後策略狀態仍算持有中，直到出場訊號才重置（與工具通知一致，不會隔天再追）。
- 出場訊號日 t（收盤<50MA）→ t+1 開盤賣。
- 成本：買 0.1425%，賣 0.1425%＋證交稅 0.3%（牌告，未計折扣）。
- 防偷看：所有篩選只用訊號日（含）以前的資料。
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("WATCHLIST_ROOT", os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "scanner"))
sys.path.insert(0, os.path.join(HERE, "..", "scanner"))
import indicators as ind  # noqa: E402

BUY_COST = 0.001425
SELL_COST = 0.001425 + 0.003
COMMON_RE = re.compile(r"^[1-9]\d{3}$")


def load(root=ROOT):
    bars = defaultdict(list)
    names = {}
    taiex = []
    dates = set()
    for m in ("twse", "tpex"):
        d = os.path.join(root, "data", "raw", m)
        if os.path.isdir(d):
            dates |= {x[:8] for x in os.listdir(d) if x.endswith(".json.gz")}
    for s in sorted(dates):
        for m in ("twse", "tpex"):
            p = os.path.join(root, "data", "raw", m, s + ".json.gz")
            if not os.path.exists(p):
                continue
            with gzip.open(p, "rt", encoding="utf-8") as f:
                day = json.load(f)
            if m == "twse" and day.get("index", {}).get("TAIEX"):
                taiex.append((s, day["index"]["TAIEX"]))
            for code, name, o, h, lo, c, vol, val, ex in day["rows"]:
                if not COMMON_RE.match(code) or "-DR" in name or c is None or o is None:
                    continue
                names[code] = name
                bars[code].append((s, o, h, lo, c, vol, val))
    return bars, names, taiex, sorted(dates)


def features(b):
    """每根 K 棒的指標與特徵（只用當日與以前）。"""
    closes = [x[4] for x in b]
    vals = [x[6] for x in b]
    ma = {n: ind.sma_series(closes, n) for n in ind.PERIODS}
    v20 = ind.sma_series(vals, 20)
    out = []
    for i in range(len(b)):
        out.append({
            "ma20": ma[20][i], "ma50": ma[50][i], "ma100": ma[100][i], "ma200": ma[200][i],
            "val20": v20[i],
            "ret60": (closes[i] / closes[i - 60] - 1) if i >= 60 else None,
            "ma20_up": (ma[20][i] is not None and i >= 5 and ma[20][i - 5] is not None and ma[20][i] > ma[20][i - 5]),
            "ma50_up": (ma[50][i] is not None and i >= 5 and ma[50][i - 5] is not None and ma[50][i] > ma[50][i - 5]),
        })
    return out


def signal_trades(code, b):
    """依工具的狀態機產生所有「可能交易」（不考慮資金上限）。"""
    rows = ind.compute(b)
    fe = features(b)
    trades = []
    pos = None
    for i, r in enumerate(rows):
        if r["signal"] == "entry" and i + 1 < len(b):
            o = b[i + 1][1]
            limit = r["ma20"] * ind.CHASE_LIMIT
            f = dict(fe[i], dev20=(r["close"] / r["ma20"] - 1) * 100)
            if o <= limit:
                pos = {"code": code, "sig": b[i][0], "in_date": b[i + 1][0], "in_px": o, "feat": f}
            else:
                trades.append({"code": code, "sig": b[i][0], "skipped": True, "feat": f})
        elif r["signal"] == "exit" and pos is not None:
            if i + 1 < len(b):
                pos.update(out_date=b[i + 1][0], out_px=b[i + 1][1], open=False)
            else:
                pos.update(out_date=b[i][0], out_px=b[i][4], open=True)   # 最後一天才出場訊號：以收盤估
            trades.append(pos)
            pos = None
    if pos is not None:
        pos.update(out_date=b[-1][0], out_px=b[-1][4], open=True)
        trades.append(pos)
    for t in trades:
        if not t.get("skipped"):
            t["ret"] = (t["out_px"] * (1 - SELL_COST)) / (t["in_px"] * (1 + BUY_COST)) - 1
    return trades


# ---------- 篩選規則（候選） ----------
def rule_base(f):
    return True


def rule_liq(f):
    return f["val20"] is not None and f["val20"] >= 1e8


def rule_liq_ext(f):
    return rule_liq(f) and f["dev20"] <= 8


def rule_liq_slope(f):
    return rule_liq(f) and f["ma20_up"] and f["ma50_up"]


RULES = {
    "現行(全部訊號)": (rule_base, "val20"),
    "流動性≥1億": (rule_liq, "val20"),
    "流動性＋強勢排序": (rule_liq, "ret60"),
    "流動性＋訊號日乖離≤8%": (rule_liq_ext, "ret60"),
    "流動性＋均線向上": (rule_liq_slope, "ret60"),
}


def trade_stats(trades):
    done = [t for t in trades if not t.get("skipped")]
    if not done:
        return {"n": 0}
    rets = [t["ret"] for t in done]
    wins = [r for r in rets if r > 0]
    loss = [r for r in rets if r <= 0]
    pf = (sum(wins) / -sum(loss)) if loss and sum(loss) < 0 else None
    return {"n": len(done), "win": round(len(wins) / len(done) * 100, 1),
            "avg": round(sum(rets) / len(rets) * 100, 2),
            "median": round(sorted(rets)[len(rets) // 2] * 100, 2),
            "pf": None if pf is None else round(pf, 2),
            "worst": round(min(rets) * 100, 2), "best": round(max(rets) * 100, 2)}


def portfolio(trades, bars, dates, slots, rank_key, start=None, end=None):
    """固定格數等權：每天先賣再買；同日多個訊號依 rank_key 由大到小，額滿不買。"""
    close = {code: {x[0]: x[4] for x in b} for code, b in bars.items()}
    by_in = defaultdict(list)
    for t in trades:
        if t.get("skipped"):
            continue
        if start and t["in_date"] < start:
            continue
        if end and t["in_date"] > end:
            continue
        by_in[t["in_date"]].append(t)
    cash, held, curve, taken = 1.0, {}, [], []
    days = [d for d in dates if (not start or d >= start) and (not end or d <= end)]
    last_px = {}
    for d in days:
        for code, h in list(held.items()):
            if h["t"]["out_date"] == d and not h["t"]["open"]:
                cash += h["sh"] * h["t"]["out_px"] * (1 - SELL_COST)
                del held[code]
        for code, h in held.items():
            if d in close[code]:
                last_px[code] = close[code][d]
        equity = cash + sum(h["sh"] * last_px.get(c, h["t"]["in_px"]) for c, h in held.items())
        cands = sorted(by_in.get(d, []), key=lambda t: -(t["feat"].get(rank_key) or -1e18))
        for t in cands:
            if len(held) >= slots or t["code"] in held:
                continue
            alloc = min(cash, equity / slots)
            if alloc <= 0:
                break
            sh = alloc / (t["in_px"] * (1 + BUY_COST))
            cash -= alloc
            held[t["code"]] = {"t": t, "sh": sh}
            last_px[t["code"]] = t["in_px"]
            taken.append(t)
        for code, h in held.items():
            if d in close[code]:
                last_px[code] = close[code][d]
        curve.append((d, cash + sum(h["sh"] * last_px.get(c, h["t"]["in_px"]) for c, h in held.items())))
    if len(curve) < 2:
        return {"days": len(curve)}
    peak, mdd = 0, 0
    for _, v in curve:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    total = curve[-1][1] / curve[0][1] - 1
    years = len(curve) / 245
    cagr = (curve[-1][1] / curve[0][1]) ** (1 / years) - 1 if years > 0 and curve[-1][1] > 0 else None
    return {"days": len(curve), "from": curve[0][0], "to": curve[-1][0], "total": round(total * 100, 2),
            "cagr": None if cagr is None else round(cagr * 100, 2), "mdd": round(mdd * 100, 2),
            "trades": len(taken), "stats": trade_stats(taken)}


def benchmark(taiex, start, end):
    s = [v for d, v in taiex if start <= d <= end]
    if len(s) < 2:
        return None
    peak, mdd = 0, 0
    for v in s:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return {"total": round((s[-1] / s[0] - 1) * 100, 2), "mdd": round(mdd * 100, 2)}


def run(root, slots):
    bars, names, taiex, dates = load(root)
    all_trades = []
    for code, b in bars.items():
        if len(b) >= 201:
            all_trades += signal_trades(code, b)
    sig_dates = sorted(t["sig"] for t in all_trades)
    if not sig_dates:
        return {"error": "沒有任何訊號（歷史不足 200 日？）", "dates": len(dates)}
    first, last = sig_dates[0], dates[-1]
    span = [d for d in dates if d >= first]
    mid = span[len(span) // 2]
    res = {"data_from": dates[0], "data_to": dates[-1], "trade_from": first, "split": mid,
           "stocks": len(bars), "skipped_8pct": sum(1 for t in all_trades if t.get("skipped")), "rules": {}}
    for name, (rule, key) in RULES.items():
        ts = [t for t in all_trades if t.get("skipped") or rule(t["feat"])]
        res["rules"][name] = {
            "all_signals": trade_stats(ts),
            "portfolio_full": portfolio(ts, bars, dates, slots, key, first, last),
            "portfolio_first_half": portfolio(ts, bars, dates, slots, key, first, mid),
            "portfolio_second_half": portfolio(ts, bars, dates, slots, key, mid, last),
        }
    res["taiex"] = {"full": benchmark(taiex, first, last), "first_half": benchmark(taiex, first, mid),
                    "second_half": benchmark(taiex, mid, last)}
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slots", type=int, default=10)
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--out")
    a = ap.parse_args()
    r = run(a.root, a.slots)
    text = json.dumps(r, ensure_ascii=False, indent=1)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "backtest.json"), "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
