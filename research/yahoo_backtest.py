"""快速版回測：用 Yahoo Finance 的日線（yfinance）一次抓全市場 5 年，算近半年／一年／三年。

這是第三方資料，不是證交所官方資料，所以：
- 價格只做分割調整、不還原股息（auto_adjust=False 的 Close），和 TradingView 預設一致。
- 先跟 repo 裡證交所／櫃買官方資料的重疊區間逐日對帳，結果寫進 yahoo_check.json，差太多的股票要另外看。
- 名單用官方資料最新一天的普通股（上市 .TW、上櫃 .TWO）。
用法（GitHub Actions 上跑）：python -I research/yahoo_backtest.py --out research/results
"""
import argparse
import json
import os
import sys
import time

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as bt  # noqa: E402
import windows  # noqa: E402


def universe(root):
    bars, names, taiex, dates = bt.load(root)
    last = dates[-1]
    market = {}
    for m, suf in (("twse", ".TW"), ("tpex", ".TWO")):
        p = os.path.join(root, "data", "raw", m, last + ".json.gz")
        if os.path.exists(p):
            import gzip
            with gzip.open(p, "rt", encoding="utf-8") as f:
                for r in json.load(f)["rows"]:
                    if r[0] in bars:
                        market[r[0]] = suf
    return bars, market


def download(tickers, period, start=None, end=None):
    frames = {}
    for i in range(0, len(tickers), 150):
        chunk = tickers[i:i + 150]
        for attempt in range(3):
            try:
                kw = {"start": start, "end": end} if start else {"period": period}
                df = yf.download(chunk, **kw, interval="1d", auto_adjust=False, group_by="ticker",
                                 threads=True, progress=False)
                break
            except Exception as e:
                print("下載失敗，重試：", type(e).__name__)
                time.sleep(20 * (attempt + 1))
        else:
            continue
        for t in chunk:
            try:
                sub = df[t] if isinstance(df.columns, pd.MultiIndex) else df
                sub = sub.dropna(subset=["Open", "Close"])
                if len(sub):
                    frames[t] = sub
            except KeyError:
                pass
        time.sleep(2)
    return frames


def to_bars(sub):
    out = []
    for ts, r in sub.iterrows():
        o, h, l, c, v = (float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]), float(r["Volume"]))
        if o <= 0 or c <= 0:
            continue
        out.append((ts.strftime("%Y%m%d"), o, h, l, c, v, c * v))
    return out


def check(official, yahoo):
    """重疊日期逐日比收盤價：差異 ≤0.5% 算符合。"""
    res, bad = {"stocks": 0, "days": 0, "match": 0}, []
    for code, yb in yahoo.items():
        ob = {x[0]: x[4] for x in official.get(code, [])}
        n = m = 0
        for d, *_rest in yb:
            if d in ob:
                c = _rest[3]
                n += 1
                m += abs(c / ob[d] - 1) <= 0.005
        if n:
            res["stocks"] += 1
            res["days"] += n
            res["match"] += m
            if m / n < 0.95:
                bad.append([code, n, round(m / n * 100, 1)])
    res["match_pct"] = round(res["match"] / res["days"] * 100, 2) if res["days"] else None
    res["stocks_below_95pct"] = len(bad)
    res["examples_below_95pct"] = sorted(bad, key=lambda x: x[2])[:20]
    return res, {b[0] for b in bad}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, ".."))
    ap.add_argument("--period", default="5y")
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    official, market = universe(a.root)
    tickers = [c + s for c, s in market.items()]
    print(f"名單 {len(tickers)} 檔，開始下載 Yahoo 日線 {a.period}")
    frames = download(tickers, a.period)
    yahoo = {t.split(".")[0]: to_bars(df) for t, df in frames.items()}
    yahoo = {k: v for k, v in yahoo.items() if v}
    rep, bad = check(official, yahoo)
    rep["downloaded"] = len(yahoo)
    rep["requested"] = len(tickers)
    idx = download(["^TWII"], a.period).get("^TWII")
    taiex = [(ts.strftime("%Y%m%d"), float(r["Close"])) for ts, r in idx.iterrows()] if idx is not None else []
    clean = {k: v for k, v in yahoo.items() if k not in bad}
    dates = sorted({b[0] for v in clean.values() for b in v})
    res = {"source": "Yahoo Finance（yfinance，分割調整、不還原股息）", "excluded_mismatch": len(bad),
           "stocks_used": len(clean), "check": rep, "result": windows.compute(clean, taiex, dates)}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "yahoo_windows.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
