"""紙上交易：突破一年新高策略（研究結果見 research/breakout_design.py、stress2.py）。

規則（和回測同一套，不下單，只記帳）：
- 進場訊號（收盤後判斷）：收盤 ≥ 過去 250 個交易日最高收盤，且收盤 > 50MA，且 20 日平均成交值 ≥ 1 億
- 同一天訊號多於空位：60 日漲幅小的先買
- 最多 10 檔，每檔用「前一日總資產 ÷ 10」的錢；隔天開盤價成交
- 出場：收盤 < 50MA，隔天開盤賣
- 成本：買 0.1425%，賣 0.1425%＋證交稅 0.3%
除權息／減資／分割：官方資料是未還原股價。當天被標成除權息或無比價（ex_flag）時，用「開盤價 ÷ 前一日收盤」估算調整比例
（比例 < 0.995 或 > 1.1 才算；0.995－1.1 視為沒調整），指標用還原後的價格算，持股數依比例調整，等於股息再投入。
這是估算 [假設]：開盤價含當天跳空，誤差約 1－2%。
"""
BUY, SELL = 0.001425, 0.001425 + 0.003
SLOTS, LIQ, START_CASH = 10, 1e8, 1_000_000


def _factor(prev, ref, flagged):
    """前收盤 → 今天開盤的比例。有除權息旗標：<0.995 或 >1.1 算調整；
    沒旗標但跳超過 ±15%（台股漲跌幅 10%，只有分割、減資、停牌後恢復才會這樣）也算。"""
    if not prev or not ref:
        return 1.0
    r = max(0.05, min(20.0, ref / prev))
    if flagged:
        return r if (r < 0.995 or r > 1.1) else 1.0
    return r if (r < 0.85 or r > 1.15) else 1.0


def event_factor(b, k):
    """第 k 根的價格調整比例（除權息、分割、減資），否則 1。"""
    if k <= 0:
        return 1.0
    return _factor(b[k - 1][4], b[k][1] or b[k][4], b[k][7])


def adj_closes(b, i, n=250):
    """第 i 根往回 n 根的收盤，換算成第 i 天的價格基準（還原除權息、分割、減資）。"""
    lo = max(0, i - n + 1)
    out = [0.0] * (i - lo + 1)
    f = 1.0
    for k in range(i, lo - 1, -1):
        out[k - lo] = b[k][4] * f
        f *= event_factor(b, k)
    return out


def _sig(b, i):
    """b: 某檔的 K 棒 list[(date,o,h,l,c,vol,val,ex)]，i: 索引。回傳 (是否進場訊號, 是否出場, 60日漲幅)。"""
    if i < 249:
        return False, False, None
    closes = adj_closes(b, i, 250)
    c = closes[-1]
    ma50 = sum(closes[-50:]) / 50
    vals = [x[6] or 0 for x in b[i - 19:i + 1]]
    liq = sum(vals) / 20 >= LIQ
    ent = liq and c >= max(closes) and c > ma50
    r60 = c / closes[-61] - 1 if closes[-61] else None
    return ent, c < ma50, r60


def _reason(b, i, sell=False):
    closes = adj_closes(b, i, 250)
    c = closes[-1]
    ma50 = sum(closes[-50:]) / 50
    if sell:
        return {"close": c, "ma50": round(ma50, 2), "d50": round(c / ma50 * 100 - 100, 1)}
    return {"close": c, "d50": round(c / ma50 * 100 - 100, 1), "r60": round((c / closes[-61] - 1) * 100, 1),
            "val": round(sum((x[6] or 0) for x in b[i - 19:i + 1]) / 20 / 1e8, 1)}


def locked_up(b, k):
    """開盤就漲停鎖死（開＝高、比前收 ≥ +9.5%）：買不到。"""
    if k <= 0 or not b[k][1] or not b[k - 1][4]:
        return False
    return b[k][1] >= b[k][2] and b[k][1] / b[k - 1][4] >= 1.095 and not b[k][7]


def locked_down(b, k):
    """開盤就跌停鎖死（開＝低、比前收 ≤ −9.5%）：賣不掉。"""
    if k <= 0 or not b[k][1] or not b[k - 1][4]:
        return False
    return b[k][1] <= b[k][3] and b[k][1] / b[k - 1][4] <= 0.905 and not b[k][7]


def _fee(amount, rate, min_fee):
    return max(amount * rate, min_fee) if amount > 0 else 0.0


def index_bars(bars):
    """code -> {date: idx}"""
    return {code: {x[0]: k for k, x in enumerate(b)} for code, b in bars.items()}


def new_state(start_date, b0050_close, slots=SLOTS, cash=START_CASH, int_shares=False, min_fee=0):
    """int_shares：只能買整數股（零股）；min_fee：每筆最低手續費（元）。"""
    return {"rule": f"突破一年新高｜跌破50MA出場｜{slots}檔｜60日漲幅小的先", "slots": slots, "start": start_date, "last_date": None,
            "cash": cash, "cash0": cash, "opts": {"int_shares": int_shares, "min_fee": min_fee}, "pos": {}, "pending": {"buy": [], "sell": [], "signal_date": None},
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
    opts = st.get("opts", {})
    mf = opts.get("min_fee", 0)
    for code in list(st["pos"]):   # 連續 20 個交易日沒成交（長期停牌、下市）：以最後收盤價結算 [假設]
        p = st["pos"][code]
        if idx.get(code, {}).get(d) is None:
            p["miss"] = p.get("miss", 0) + 1
            if p["miss"] >= 20:
                last = [x for x in bars.get(code, []) if x[0] <= d]
                px = last[-1][4] if last else p["px"]
                st["cash"] += p["sh"] * px * (1 - SELL)
                st["trades"].append({"code": code, "buy_date": p["date"], "buy": p["px"], "sell_date": d, "sell": px,
                                     "ret": round((px * (1 - SELL)) / (p["px"] * (1 + BUY)) * 100 - 100, 2), "note": "停牌20日，以最後收盤結算"})
                del st["pos"][code]
                if code in pend["sell"]:
                    pend["sell"].remove(code)
        else:
            p["miss"] = 0
    for code, p in st["pos"].items():   # 除權息／分割／減資：股數依比例調整，市值不跳
        k = idx.get(code, {}).get(d)
        if k is not None:
            f = event_factor(bars[code], k)
            if f != 1.0:
                p["sh"] /= f
                p["px"] *= f   # 成本也換算到新基準，報酬率才連續
                p.setdefault("adj", []).append([d, round(f, 4)])
    if pend["signal_date"] and pend["signal_date"] < d:
        keep_sell = []
        for code in pend["sell"]:
            k = idx.get(code, {}).get(d)
            if k is None or not bars[code][k][1] or locked_down(bars[code], k):
                keep_sell.append(code)   # 停牌或開盤跌停鎖死：下個交易日再賣
                continue
            p = st["pos"].pop(code)
            px = bars[code][k][1]
            gross = p["sh"] * px
            st["cash"] += gross - _fee(gross, SELL - 0.003, mf) - gross * 0.003
            st["trades"].append({"code": code, "buy_date": p["date"], "buy": p["px"], "sell_date": d, "sell": px,
                                 "ret": round((px * (1 - SELL)) / (p["px"] * (1 + BUY)) * 100 - 100, 2)})
        eq_prev = _equity(st, bars, idx, prev_d) if prev_d else st["cash"]
        for code in pend["buy"]:
            if len(st["pos"]) >= slots:
                break
            k = idx.get(code, {}).get(d)
            if k is None or not bars[code][k][1] or locked_up(bars[code], k):
                continue   # 停牌或開盤漲停鎖死：買不到，放棄
            px = bars[code][k][1]
            alloc = min(st["cash"], eq_prev / slots)
            if alloc < 1:
                break
            sh = alloc / (px * (1 + BUY))
            if opts.get("int_shares"):
                sh = float(int(sh))
                while sh > 0 and sh * px + _fee(sh * px, BUY, mf) > alloc:
                    sh -= 1
                if sh <= 0:
                    continue   # 錢不夠買 1 股
            cost = sh * px + _fee(sh * px, BUY, mf)
            st["pos"][code] = {"sh": sh, "px": px, "date": d}
            st["cash"] -= cost
        pend = {"buy": [], "sell": keep_sell, "signal_date": None}
    eq = _equity(st, bars, idx, d)
    bval = None
    if b0050 and st.get("b0050_start"):
        o5, c5, ex5 = b0050 if isinstance(b0050, (tuple, list)) else (None, b0050, 0)
        units = st.get("b_units") or st.get("cash0", START_CASH) / st["b0050_start"]
        prev = st.get("b_prev")
        if prev:
            units /= _factor(prev, o5 or c5, ex5)   # 0050 分割或配息：單位數調整，等於配息再投入
        st["b_units"], st["b_prev"] = units, c5
        bval = round(units * c5)
    st["history"].append({"date": d, "equity": round(eq), "b0050": bval})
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
    ranked = [c for _, c in cands[:5]]   # 最推薦：照回測驗證過的排序（60日漲幅小的先）取前 5
    for c in set(buys) | set(ranked):
        why[c] = _reason(bars[c], idx[c][d])
    st["pending"] = {"buy": buys, "sell": sells, "signal_date": d, "all_candidates": len(cands), "why": why, "ranked": ranked}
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


def summary(st, names, bars, revenue=None):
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
        "equity": last["equity"] if last else st.get("cash0", START_CASH),
        "ret": round(last["equity"] / st.get("cash0", START_CASH) * 100 - 100, 2) if last else 0,
        "ret_0050": round(last["b0050"] / st.get("cash0", START_CASH) * 100 - 100, 2) if last and last["b0050"] else None,
        "cash": round(st["cash"]), "positions": pos,
        "next_buy": [{"code": c, "name": names.get(c, ""), **pend.get("why", {}).get(c, {})} for c in pend["buy"]],
        "next_sell": [{"code": c, "name": names.get(c, ""), **(pend.get("why", {}).get(c) if isinstance(pend.get("why", {}).get(c), dict) else {"note": pend.get("why", {}).get(c, "")})} for c in pend["sell"]],
        "candidates": pend.get("all_candidates", 0),
        "top": [{"code": c, "name": names.get(c, ""), "rank": k, "bought": c in pend["buy"],
                 **pend.get("why", {}).get(c, {}), "rev": (revenue or {}).get(c)}
                for k, c in enumerate(pend.get("ranked", []), 1)],
        "closed": len(tr), "win": round(sum(t["ret"] > 0 for t in tr) / len(tr) * 100, 1) if tr else None,
        "history": h[-400:], "recent_trades": tr[-30:],
    }
