"""紙上交易：突破一年新高策略（研究結果見 research/breakout_design.py、stress2.py）。

規則（和回測同一套，不下單，只記帳）：
- 進場訊號（收盤後判斷）：收盤 ≥ 過去 250 個交易日最高收盤，且收盤 > 50MA，且 20 日平均成交值 ≥ 1 億
- 同一天訊號多於空位：60 日漲幅小的先買
- 最多 10 檔，每檔用「前一日總資產 ÷ 10」的錢；隔天開盤價成交
- 出場：收盤 < 50MA，隔天開盤賣
- 成本：買 0.1425%，賣 0.1425%＋證交稅 0.3%
注意：官方資料是未還原股價，除息日持股市值會掉、股息不計入，對策略偏保守。
"""
BUY, SELL = 0.001425, 0.001425 + 0.003
SLOTS, LIQ, START_CASH = 10, 1e8, 1_000_000


def _sig(b, i):
    """b: 某檔的 K 棒 list[(date,o,h,l,c,vol,val,ex)]，i: 索引。回傳 (是否進場訊號, 是否出場, 60日漲幅)。"""
    if i < 249:
        return False, False, None
    closes = [x[4] for x in b[i - 249:i + 1]]
    c = closes[-1]
    ma50 = sum(closes[-50:]) / 50
    vals = [x[6] or 0 for x in b[i - 19:i + 1]]
    liq = sum(vals) / 20 >= LIQ
    ent = liq and c >= max(closes) and c > ma50
    r60 = c / b[i - 60][4] - 1 if b[i - 60][4] else None
    return ent, c < ma50, r60


def _reason(b, i, sell=False):
    closes = [x[4] for x in b[i - 249:i + 1]]
    c = closes[-1]
    ma50 = sum(closes[-50:]) / 50
    if sell:
        return {"close": c, "ma50": round(ma50, 2), "d50": round(c / ma50 * 100 - 100, 1)}
    return {"close": c, "d50": round(c / ma50 * 100 - 100, 1), "r60": round((c / b[i - 60][4] - 1) * 100, 1),
            "val": round(sum((x[6] or 0) for x in b[i - 19:i + 1]) / 20 / 1e8, 1)}


def index_bars(bars):
    """code -> {date: idx}"""
    return {code: {x[0]: k for k, x in enumerate(b)} for code, b in bars.items()}


def new_state(start_date, b0050_close, slots=SLOTS):
    return {"rule": f"突破一年新高｜跌破50MA出場｜{slots}檔｜60日漲幅小的先", "slots": slots, "start": start_date, "last_date": None,
            "cash": START_CASH, "pos": {}, "pending": {"buy": [], "sell": [], "signal_date": None},
            "b0050_start": b0050_close, "history": [], "trades": []}


def _equity(st, bars, idx, d, field=4):
    eq = st["cash"]
    for code, p in st["pos"].items():
        k = idx.get(code, {}).get(d)
        if k is None:   # 當天無成交：用最後一筆收盤
            ks = [x for x in bars.get(code, []) if x[0] <= d]
            px = ks[-1][4] if ks else p["px"]
        else:
            px = bars[code][k][field]
        eq += p["sh"] * px
    return eq


def step(st, bars, idx, d, b0050):
    """處理交易日 d：先用 d 的開盤價執行昨天的單，再用 d 的收盤算明天的單。"""
    pend = st["pending"]
    prev_d = st["last_date"]
    slots = st.get("slots", SLOTS)
    if pend["signal_date"] and pend["signal_date"] < d:
        keep_sell = []
        for code in pend["sell"]:
            k = idx.get(code, {}).get(d)
            if k is None or not bars[code][k][1]:
                keep_sell.append(code)   # 停牌：明天再賣
                continue
            p = st["pos"].pop(code)
            px = bars[code][k][1]
            st["cash"] += p["sh"] * px * (1 - SELL)
            st["trades"].append({"code": code, "buy_date": p["date"], "buy": p["px"], "sell_date": d, "sell": px,
                                 "ret": round((px * (1 - SELL)) / (p["px"] * (1 + BUY)) * 100 - 100, 2)})
        eq_prev = _equity(st, bars, idx, prev_d) if prev_d else st["cash"]
        for code in pend["buy"]:
            if len(st["pos"]) >= slots:
                break
            k = idx.get(code, {}).get(d)
            if k is None or not bars[code][k][1]:
                continue
            px = bars[code][k][1]
            alloc = min(st["cash"], eq_prev / slots)
            if alloc < 1:
                break
            st["pos"][code] = {"sh": alloc / (px * (1 + BUY)), "px": px, "date": d}
            st["cash"] -= alloc
        pend = {"buy": [], "sell": keep_sell, "signal_date": None}
    eq = _equity(st, bars, idx, d)
    st["history"].append({"date": d, "equity": round(eq), "b0050": round(START_CASH * b0050 / st["b0050_start"]) if b0050 else None})
    # 收盤後判斷明天的單
    sells = list(pend["sell"])
    why = {c: "停牌，延後賣出" for c in sells}
    for code in st["pos"]:
        k = idx.get(code, {}).get(d)
        if k is not None and code not in sells and _sig(bars[code], k)[1]:
            sells.append(code)
            why[code] = _reason(bars[code], k, sell=True)
    free = slots - len(st["pos"]) + len(sells)
    cands = []
    for code, ix in idx.items():
        k = ix.get(d)
        if k is None or code in st["pos"]:
            continue
        ent, _, r60 = _sig(bars[code], k)
        if ent and r60 is not None:
            cands.append((r60, code))
    cands.sort()
    buys = [c for _, c in cands[:max(free, 0)]]
    for c in buys:
        why[c] = _reason(bars[c], idx[c][d])
    st["pending"] = {"buy": buys, "sell": sells, "signal_date": d, "all_candidates": len(cands), "why": why}
    st["last_date"] = d
    return st


def run(st, bars, dates, b0050_of):
    """把 st 從 last_date 之後一路推進到最後一個交易日。"""
    idx = index_bars(bars)
    for d in dates:
        if st["last_date"] and d <= st["last_date"]:
            continue
        if d < st["start"]:
            continue
        step(st, bars, idx, d, b0050_of.get(d))
    st["trades"] = st["trades"][-500:]
    return st


def summary(st, names, bars):
    h = st["history"]
    last = h[-1] if h else None
    pos = []
    for code, p in st["pos"].items():
        c = bars[code][-1][4] if code in bars else p["px"]
        pos.append({"code": code, "name": names.get(code, ""), "buy_date": p["date"], "buy": p["px"], "close": c,
                    "ret": round(c / p["px"] * 100 - 100, 2)})
    pend = st["pending"]
    tr = st["trades"]
    return {
        "rule": st["rule"], "slots": st.get("slots", SLOTS), "start": st["start"], "data_date": st["last_date"],
        "equity": last["equity"] if last else START_CASH,
        "ret": round(last["equity"] / START_CASH * 100 - 100, 2) if last else 0,
        "ret_0050": round(last["b0050"] / START_CASH * 100 - 100, 2) if last and last["b0050"] else None,
        "cash": round(st["cash"]), "positions": pos,
        "next_buy": [{"code": c, "name": names.get(c, ""), **pend.get("why", {}).get(c, {})} for c in pend["buy"]],
        "next_sell": [{"code": c, "name": names.get(c, ""), **(pend.get("why", {}).get(c) if isinstance(pend.get("why", {}).get(c), dict) else {"note": pend.get("why", {}).get(c, "")})} for c in pend["sell"]],
        "candidates": pend.get("all_candidates", 0),
        "closed": len(tr), "win": round(sum(t["ret"] > 0 for t in tr) / len(tr) * 100, 1) if tr else None,
        "history": h[-400:], "recent_trades": tr[-30:],
    }
