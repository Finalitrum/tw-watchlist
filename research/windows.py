"""近半年／一年／三年：現行策略 vs 強勢排序的報酬率、最大回撤、勝率（10檔等權組合，已扣成本）。
用法：python -I research/windows.py [--root .] [--slots 10]
只算資料足夠的區間：某區間開始日之前要有 200 個交易日暖身，不夠就標「資料不足」。
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backtest as bt  # noqa: E402

WINDOWS = {"近半年": 182, "近一年": 365, "近三年": 365 * 3}
VARIANTS = {"現行(額滿依成交值)": (bt.rule_base, "val20"), "強勢排序(流動性≥1億＋60日漲幅排序)": (bt.rule_liq, "ret60")}


def compute(bars, taiex, dates, slots=10):
    trades = []
    for code, b in bars.items():
        if len(b) >= 201:
            trades += bt.signal_trades(code, b)
    first_sig = min(t["sig"] for t in trades) if trades else None
    last = dates[-1]
    end = dt.datetime.strptime(last, "%Y%m%d").date()
    out = {"data_from": dates[0], "data_to": last, "first_possible_signal": first_sig, "windows": {}}
    for wname, days in WINDOWS.items():
        start = (end - dt.timedelta(days=days)).strftime("%Y%m%d")
        if first_sig is None or first_sig > start:
            out["windows"][wname] = {"start": start, "status": f"資料不足（最早可交易日 {first_sig}）"}
            continue
        w = {"start": start, "end": last, "taiex": bt.benchmark(taiex, start, last)}
        for vname, (rule, key) in VARIANTS.items():
            ts = [t for t in trades if t.get("skipped") or rule(t["feat"])]
            sig_in = [t for t in ts if not t.get("skipped") and start <= t["in_date"] <= last]
            p = bt.portfolio(ts, bars, dates, slots, key, start, last)
            w[vname] = {"組合報酬%": p.get("total"), "年化%": p.get("cagr"), "最大回撤%": p.get("mdd"),
                        "組合交易筆數": p.get("trades"), "組合勝率%": p.get("stats", {}).get("win"),
                        "組合每筆平均%": p.get("stats", {}).get("avg"),
                        "全部訊號筆數": len(sig_in), "全部訊號勝率%": bt.trade_stats(sig_in).get("win")}
        out["windows"][wname] = w
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, ".."))
    ap.add_argument("--slots", type=int, default=10)
    a = ap.parse_args()
    bars, names, taiex, dates = bt.load(a.root)
    print(json.dumps(compute(bars, taiex, dates, a.slots), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
