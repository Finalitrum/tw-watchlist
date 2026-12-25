"""均線、正序判斷、訊號狀態機與標籤。純函式，方便測試。"""

CHASE_LIMIT = 1.08   # 最高可追價 = 訊號日 20MA × 1.08
PERIODS = (20, 50, 100, 200)

LABEL_EXIT = "出場"
LABEL_ENTRY = "進場區"
LABEL_WAIT = "等待"
LABEL_NOT_ALIGNED = "尚未正序"


def sma_series(closes, n):
    """回傳與 closes 等長的 list；資料不足 n 筆的位置為 None。"""
    out = [None] * len(closes)
    s = 0.0
    for i, c in enumerate(closes):
        s += c
        if i >= n:
            s -= closes[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def is_aligned(m20, m50, m100, m200):
    if None in (m20, m50, m100, m200):
        return False
    return m20 > m50 > m100 > m200


def entry_condition(close, m20, m50, m100, m200):
    return is_aligned(m20, m50, m100, m200) and close > m20


def exit_condition(close, m50):
    return m50 is not None and close < m50


def label_for(close, m20, m50, m100, m200):
    """依規格 v2 的順序判斷。資料不足 200 日時回傳 None。"""
    if m200 is None:
        return None
    if close < m50:
        return LABEL_EXIT
    aligned = is_aligned(m20, m50, m100, m200)
    if aligned and close > m20:
        return LABEL_ENTRY
    if aligned and m50 <= close <= m20:
        return LABEL_WAIT
    return LABEL_NOT_ALIGNED


def compute(bars):
    """bars: [(date, open, high, low, close, volume_shares, value), ...] 依日期排序。

    回傳每日的指標與訊號 list，以及最後的策略狀態。
    訊號：空手且符合進場條件 → "entry"，狀態變持有中；持有中且收盤 < 50MA → "exit"，狀態變空手。
    """
    closes = [b[4] for b in bars]
    mas = {n: sma_series(closes, n) for n in PERIODS}
    holding = False
    rows = []
    for i, b in enumerate(bars):
        c = b[4]
        m20, m50, m100, m200 = (mas[n][i] for n in PERIODS)
        signal = None
        if m200 is not None:
            if not holding and entry_condition(c, m20, m50, m100, m200):
                holding = True
                signal = "entry"
            elif holding and exit_condition(c, m50):
                holding = False
                signal = "exit"
        rows.append({
            "date": b[0], "close": c,
            "ma20": m20, "ma50": m50, "ma100": m100, "ma200": m200,
            "aligned": is_aligned(m20, m50, m100, m200),
            "label": label_for(c, m20, m50, m100, m200),
            "signal": signal, "holding": holding,
        })
    return rows


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b - 1.0) * 100.0


def max_chase(m20, aligned):
    if not aligned or m20 is None:
        return None
    return m20 * CHASE_LIMIT
