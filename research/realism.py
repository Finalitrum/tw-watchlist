"""貼近實戰（官方資料 2023/9－2026/12，紙上交易程式）：
1) 存活者偏差：全部股票（含之後下市、停牌的）vs 只用到期末還在交易的股票
2) 漲停買不到、跌停賣不掉：已是紙上程式預設；另跑一版關掉，看影響
3) 小資金：10萬／30萬／100萬／300萬，只能買整數股（零股），每筆手續費最低 20 元
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scanner"))
import build, paper  # noqa

START = "20230901"

def run(bars, dates, b0050, **kw):
    d0 = min(d for d in b0050 if d >= START)
    st = paper.run(paper.new_state(d0, b0050[d0][1], **kw), bars, dates, b0050)
    h = st["history"]; c0 = st["cash0"]
    eq = [x["equity"] for x in h]; peak, mdd = eq[0], 0
    for v in eq:
        peak = max(peak, v); mdd = min(mdd, v / peak - 1)
    return {"ret": round(eq[-1] / c0 * 100 - 100, 1), "mdd": round(mdd * 100, 1), "trades": len(st["trades"]),
            "0050": round(h[-1]["b0050"] / c0 * 100 - 100, 1)}

def one(name, out):
    b0050 = {}
    bars, names, _, _, dates = build.load_bars(keep=100000, extra=b0050)
    last = dates[-1]
    if name == "全部股票(含下市)":
        r = run(bars, dates, b0050)
    elif name == "只用期末還在的股票":
        surv = {c: b for c, b in bars.items() if b[-1][0] == last}
        r = run(surv, dates, b0050); r["dropped"] = len(bars) - len(surv)
    elif name == "不管漲跌停(假設都成交)":
        paper.locked_up = paper.locked_down = lambda b, k: False
        r = run(bars, dates, b0050)
    else:
        cap = int(name)
        r = run(bars, dates, b0050, cash=cap, int_shares=True, min_fee=20)
        name = f"本金{cap//10000}萬｜整數股＋最低手續費20元"
    json.dump({name: r}, open(out, "w"), ensure_ascii=False)
    print(name, r, flush=True)


def main(out):
    b0050 = {}
    bars, names, _, _, dates = build.load_bars(keep=100000, extra=b0050)
    last = dates[-1]
    res = {"period": [START, last]}
    res["全部股票(含下市)"] = run(bars, dates, b0050)
    surv = {c: b for c, b in bars.items() if b[-1][0] == last}
    res["dropped_not_trading_at_end"] = len(bars) - len(surv)
    res["只用期末還在的股票"] = run(surv, dates, b0050)
    lu, ld = paper.locked_up, paper.locked_down
    paper.locked_up = paper.locked_down = lambda b, k: False
    res["不管漲跌停(假設都成交)"] = run(bars, dates, b0050)
    paper.locked_up, paper.locked_down = lu, ld
    for cap in (100_000, 300_000, 1_000_000, 3_000_000):
        res[f"本金{cap//10000}萬｜整數股＋最低手續費20元"] = run(bars, dates, b0050, cash=cap, int_shares=True, min_fee=20)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    if len(sys.argv) > 2:
        one(sys.argv[2], sys.argv[1])
    else:
        main(sys.argv[1])
