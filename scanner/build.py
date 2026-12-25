"""每日排程主程式：補齊歷史 → 重算全市場 → 產生網頁資料 → 有新訊號才通知。

用法：
  python -I scanner/build.py            # 正常執行（會連網）
  python -I scanner/build.py --offline  # 不連網，只用 data/ 既有資料重算（測試用）
  python -I scanner/build.py --no-notify
"""
import datetime as dt
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import indicators as ind  # noqa: E402
import notify
import fundamentals  # noqa: E402
import paper  # noqa: E402
import sources  # noqa: E402
import store  # noqa: E402

NEED_DAYS = int(os.environ.get("NEED_DAYS", 270))      # 至少要幾個交易日（200MA ＋ 狀態機暖身）
MAX_PROBES = int(os.environ.get("MAX_PROBES", 460))    # 每次執行最多試抓幾個日期（每個日期上市＋上櫃各一次）
TIME_BUDGET = int(os.environ.get("TIME_BUDGET_SEC", 2400))   # 補歷史最多花幾秒；超過就先用現有資料，下次再補
INST_DAYS = 20           # 三大法人保留天數
HIST_BARS = 260          # K 線抽屜輸出幾根
TZ = dt.timezone(dt.timedelta(hours=8))
COMMON_RE = re.compile(r"^[1-9]\d{3}$")


def today_tw():
    return dt.datetime.now(TZ)


def is_common(code, name):
    return bool(COMMON_RE.match(code)) and "-DR" not in name


def ymd(d):
    return d.strftime("%Y%m%d")


def weekdays_back(start, n):
    d = start
    while n > 0:
        if d.weekday() < 5:
            yield d
            n -= 1
        d -= dt.timedelta(days=1)


# ---------- 1. 補資料 ----------

def update_history(now, log):
    cal = store.load_json("data/calendar.json", {"holidays": []})
    holidays = set(cal["holidays"])
    have = {m: set(store.stored_dates(m)) for m in ("twse", "tpex")}
    today = now.date()
    # 15:00 前不抓今天（資料還沒出來）
    start = today if now.hour >= 15 else today - dt.timedelta(days=1)
    probes = 0
    trading = 0
    t0 = time.time()
    for d in weekdays_back(start, 10_000):
        s = ymd(d)
        if s in holidays:
            continue
        if s in have["twse"] and s in have["tpex"]:
            trading += 1
            if trading >= NEED_DAYS:
                break
            continue
        if time.time() - t0 > TIME_BUDGET:
            log.append(f"補歷史已用滿 {TIME_BUDGET} 秒，先用現有資料，下次執行會繼續補。")
            break
        if probes >= MAX_PROBES:
            log.append(f"本次試抓已達上限 {MAX_PROBES} 個日期，下次執行會繼續補。")
            break
        probes += 1
        got = {}
        for m, fn in (("twse", sources.fetch_twse), ("tpex", sources.fetch_tpex)):
            if s in have[m]:
                got[m] = True
                continue
            try:
                day = fn(s)
            except sources.FetchError as e:
                log.append(f"{m} {s} 抓取失敗：{e}")
                day = "error"
            if isinstance(day, dict) and day["rows"]:
                store.save_day(day)
                have[m].add(s)
                got[m] = True
            else:
                got[m] = day  # None＝無資料，"error"＝失敗
        if got.get("twse") is True or got.get("tpex") is True:
            trading += 1
        elif got.get("twse") is None and got.get("tpex") is None and d < today:
            holidays.add(s)   # 兩邊都明確回「無資料」才記成非交易日
        if trading >= NEED_DAYS:
            break
    cal["holidays"] = sorted(holidays)
    store.save_json("data/calendar.json", cal)
    return probes


def update_inst(dates, log, offline):
    """三大法人：只保留最近 INST_DAYS 個交易日。"""
    inst = store.load_json("data/inst/inst.json", {})
    want = dates[-INST_DAYS:]
    broken = set()   # 某市場這次抓失敗就不再重試，避免整個排程卡住
    for s in want:
        if s in inst or offline:
            continue
        day = {}
        for name, fn in (("twse", sources.fetch_twse_inst), ("tpex", sources.fetch_tpex_inst)):
            if name in broken:
                continue
            try:
                part = fn(s)
            except sources.FetchError as e:
                log.append(f"{name} 三大法人 {s} 抓取失敗，本次不再重試：{e}")
                broken.add(name)
                part = None
            if part:
                day.update(part)
        if day:
            inst[s] = day
    inst = {k: inst[k] for k in sorted(inst)[-INST_DAYS:]}
    store.save_json("data/inst/inst.json", inst, compact=True)
    return inst


def update_tdcc(now, log, offline):
    """集保股權分散表只公布最新一週，所以每週存一份，才能算週變化。"""
    snaps = store.load_json("data/tdcc/snapshots.json", {})
    if not offline:
        latest = max(snaps) if snaps else None
        stale = latest is None or (now.date() - dt.datetime.strptime(latest, "%Y%m%d").date()).days >= 6
        if stale:
            try:
                date, big = sources.fetch_tdcc()
                if date and big:
                    snaps[date] = big
            except sources.FetchError as e:
                log.append(f"集保股權分散表抓取失敗：{e}")
    snaps = {k: snaps[k] for k in sorted(snaps)[-8:]}
    store.save_json("data/tdcc/snapshots.json", snaps, compact=True)
    return snaps


# ---------- 2. 計算 ----------

def load_bars(keep=None, extra=None):
    """回傳 (bars_by_code, names, market_of, taiex_series, all_dates)。
    keep：保留最近幾個日期（預設一年多）；extra：dict，傳入時順便收 0050 收盤 {date: close}。"""
    bars, names, market_of, taiex = {}, {}, {}, []
    dates = sorted(set(store.stored_dates("twse")) | set(store.stored_dates("tpex")))
    dates = dates[-(keep or (min(NEED_DAYS, 270) + 40)):]   # 每日畫面只需要最近一年多
    for s in dates:
        for m in ("twse", "tpex"):
            day = store.load_day(m, s)
            if not day:
                continue
            if m == "twse" and day.get("index", {}).get("TAIEX"):
                taiex.append((s, day["index"]["TAIEX"]))
            for code, name, o, h, lo, c, vol, val, ex in day["rows"]:
                if extra is not None and code == "0050" and c:
                    extra[s] = (o, c, ex)   # 0050：開盤、收盤、除權息旗標（基準要還原分割與配息）
                if not is_common(code, name):
                    continue
                names[code] = name
                market_of[code] = m
                if c is None:
                    continue   # 當日無成交：不算一根 K 棒（與 TradingView 一致）
                bars.setdefault(code, []).append((s, o, h, lo, c, vol, val, ex))
    return bars, names, market_of, taiex, dates


def r2(x):
    return None if x is None else round(x, 2)


def compute_all(bars, names, market_of, data_date):
    stocks, rows_by_code = {}, {}
    common_total = sum(1 for c in names)
    with200 = 0
    for code, b in bars.items():
        rows = ind.compute([(x[0], x[1], x[2], x[3], x[4], x[5], x[6]) for x in b])
        rows_by_code[code] = rows
        last = rows[-1]
        prev = rows[-2] if len(rows) > 1 else None
        if last["ma200"] is not None:
            with200 += 1
        ex_recent = any(x[7] for x in b[-200:])
        lb = b[-1]
        stocks[code] = {
            "n": names[code], "m": market_of[code], "d": last["date"],
            "c": last["close"], "chg": r2(ind.pct(last["close"], prev["close"])) if prev else None,
            "ma": [r2(last["ma20"]), r2(last["ma50"]), r2(last["ma100"]), r2(last["ma200"])],
            "al": last["aligned"], "lb": last["label"],
            "d20": r2(ind.pct(last["close"], last["ma20"])), "d50": r2(ind.pct(last["close"], last["ma50"])),
            "mc": r2(ind.max_chase(last["ma20"], last["aligned"])),
            "vol": round((lb[5] or 0) / 1000), "val": round(lb[6] or 0),
            "ex": 1 if ex_recent else 0, "h": 1 if last["holding"] else 0,
            "sig": last["signal"] if last["date"] == data_date else None,
            "stale": 0 if last["date"] == data_date else 1,
        }
    coverage = {"common": common_total, "with200": with200,
                "pct": round(with200 / common_total * 100, 1) if common_total else 0}
    return stocks, rows_by_code, coverage


def taiex_light(taiex):
    if len(taiex) < 200:
        return {"close": taiex[-1][1] if taiex else None, "aligned": None, "note": "加權指數歷史不足 200 日"}
    closes = [x[1] for x in taiex]
    m = {n: ind.sma_series(closes, n)[-1] for n in ind.PERIODS}
    return {"close": closes[-1], "date": taiex[-1][0], "ma": [r2(m[20]), r2(m[50]), r2(m[100]), r2(m[200])],
            "aligned": ind.is_aligned(m[20], m[50], m[100], m[200]), "above20": closes[-1] > m[20]}


def write_site(stocks, rows_by_code, bars, coverage, taiex, inst, tdcc, watch, data_date, now, log):
    out = store.path("site", "data")
    os.makedirs(os.path.join(out, "hist"), exist_ok=True)
    for f in os.listdir(os.path.join(out, "hist")):
        os.remove(os.path.join(out, "hist", f))
    # 大戶持股
    snap_dates = sorted(tdcc)
    big = {}
    if snap_dates:
        cur = tdcc[snap_dates[-1]]
        prev = tdcc[snap_dates[-2]] if len(snap_dates) > 1 else {}
        for code in stocks:
            if code in cur:
                p = prev.get(code)
                big[code] = [cur[code], None if p is None else round(cur[code] - p, 2)]
    for code, s in stocks.items():
        if code in big:
            s["big"] = big[code]
    store.save_json("site/data/market.json", {
        "data_date": data_date, "generated_at": now.isoformat(timespec="minutes"),
        "coverage": coverage, "taiex": taiex,
        "tdcc_week": snap_dates[-1] if snap_dates else None,
        "tdcc_weeks": len(snap_dates),
        "stocks": stocks, "log": log[-20:],
    }, compact=True)
    store.save_json("site/data/watchlist.json", {"codes": list(watch)})
    # K 線：觀察清單＋進場區
    want = set(watch) | {c for c, s in stocks.items() if s["lb"] == ind.LABEL_ENTRY}
    inst_dates = sorted(inst)
    for code in want:
        if code not in bars:
            continue
        b = bars[code][-HIST_BARS:]
        rows = rows_by_code[code][-HIST_BARS:]
        store.save_json(f"site/data/hist/{code}.json", {
            "code": code, "name": stocks[code]["n"],
            "bars": [[x[0], x[1], x[2], x[3], x[4], round((x[5] or 0) / 1000)] for x in b],
            "ma": [[r2(r["ma20"]), r2(r["ma50"]), r2(r["ma100"]), r2(r["ma200"])] for r in rows],
            "sig": [[r["date"], r["signal"]] for r in rows if r["signal"]],
            "inst": [[d] + [round(v / 1000) for v in inst[d][code]] for d in inst_dates if code in inst[d]],
        }, compact=True)


# ---------- 3. 訊號與通知 ----------

def collect_signals(stocks, watch, data_date):
    out = []
    for code in watch:
        s = stocks.get(code)
        if not s or s["sig"] is None or s["d"] != data_date:
            continue
        out.append({"code": code, "name": s["n"], "type": s["sig"], "close": s["c"],
                    "dev20": s["d20"], "dev50": s["d50"], "max_chase": s["mc"]})
    return out


def main(argv):
    if "--backfill" in argv:   # 只補歷史（回測用），不重算、不通知
        log = []
        probes = update_history(today_tw(), log)
        print(f"補歷史：試抓 {probes} 個日期")
        for line in log:
            print("・" + line)
        return 0
    offline = "--offline" in argv
    no_notify = "--no-notify" in argv
    now = today_tw()
    log = []
    if not offline:
        probes = update_history(now, log)
        log.append(f"試抓 {probes} 個日期")
    b0050 = {}
    bars, names, market_of, taiex_series, dates = load_bars(extra=b0050)
    if not bars:
        print("沒有任何行情資料。")
        return 1
    data_date = max(b[-1][0] for b in bars.values())
    inst = update_inst([d for d in dates if d <= data_date], log, offline)
    tdcc = update_tdcc(now, log, offline)
    watch = store.load_json("config/watchlist.json", {"codes": []})["codes"]
    stocks, rows_by_code, coverage = compute_all(bars, names, market_of, data_date)
    write_site(stocks, rows_by_code, bars, coverage, taiex_light(taiex_series), inst, tdcc, watch, data_date, now, log)

    revenue = fundamentals.load_revenue(now.strftime("%Y%m%d"), log, offline)
    books = {}
    for key, slots in (("paper", 10), ("paper20", 20)):   # 主帳 10 檔；對照帳 20 檔（壓力測試顯示檔數多、回撤小）
        pst = store.load_json(f"data/{key}.json", None) or paper.new_state(data_date, (b0050.get(data_date) or (None, None))[1], slots)
        pst = paper.run(pst, bars, [d for d in dates if d <= data_date], b0050)
        store.save_json(f"data/{key}.json", pst, compact=True)
        books[key] = paper.summary(pst, names, bars, revenue)
    psum = books["paper"]
    psum["alt20"] = {k: books["paper20"][k] for k in ("ret", "ret_0050", "start", "data_date", "closed", "win")}
    store.save_json("site/data/paper.json", {"main": psum, "alt20": books["paper20"]}, compact=True)
    log.append(f"紙上交易：持有 {len(psum['positions'])} 檔，下個交易日買 {len(psum['next_buy'])}、賣 {len(psum['next_sell'])}")

    state = store.load_json("data/state.json", {"last_notified_date": None, "signals": []})
    signals = collect_signals(stocks, watch, data_date)
    if state.get("last_notified_date") == data_date:
        print(f"{data_date} 已處理過，不重複通知。")
    else:
        channel, ok = ("skipped", True) if no_notify else notify.send(data_date, signals, paper=psum)
        print(f"資料日期 {data_date}；新訊號 {len(signals)} 個；通知管道 {channel}；成功 {ok}")
        if ok:
            state["last_notified_date"] = data_date
            state["signals"] = (state.get("signals", []) + [dict(x, date=data_date) for x in signals])[-200:]
    store.save_json("data/state.json", state)
    store.save_json("site/data/signals.json", {"data_date": data_date, "today": signals,
                                              "recent": state.get("signals", [])[-60:]}, compact=True)
    print(f"涵蓋率：{coverage['with200']}/{coverage['common']}（{coverage['pct']}%）")
    for line in log:
        print("・" + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
