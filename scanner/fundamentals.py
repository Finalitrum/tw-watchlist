"""月營收（官方開放資料）：上市 openapi.twse.com.tw t187ap05_L、上櫃 tpex openapi mopsfin_t187ap05_O。
只當參考資訊顯示，沒有進回測。抓不到就回空 dict，畫面顯示「未提供」。
"""
import json

import sources
import store

URLS = {"twse": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
        "tpex": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"}


def _key(rec, *parts):
    for k in rec:
        if all(p in k for p in parts):
            return k
    return None


def _num(v):
    try:
        return round(float(str(v).replace(",", "").strip()), 1)
    except (TypeError, ValueError):
        return None


def parse_revenue(records):
    """回傳 {代號: {"ym": "11504", "yoy": 12.3, "cum_yoy": 8.1}}；欄位名稱用關鍵字比對，格式變了就回空。"""
    out = {}
    if not isinstance(records, list) or not records:
        return out
    r0 = records[0]
    k_code = _key(r0, "公司代號")
    k_ym = _key(r0, "資料年月")
    k_yoy = _key(r0, "去年同月增減")
    k_cum = _key(r0, "前期比較增減")
    if not k_code or not k_yoy:
        return out
    for r in records:
        code = str(r.get(k_code, "")).strip()
        if code:
            out[code] = {"ym": str(r.get(k_ym, "")).strip() if k_ym else "", "yoy": _num(r.get(k_yoy)),
                         "cum_yoy": _num(r.get(k_cum)) if k_cum else None}
    return out


def load_revenue(today, log, offline=False):
    """一天抓一次，存 data/revenue.json。"""
    cache = store.load_json("data/revenue.json", {"fetched": None, "data": {}})
    if offline or cache.get("fetched") == today:
        return cache.get("data", {})
    data = {}
    for m, url in URLS.items():
        try:
            data.update(parse_revenue(json.loads(sources.http_get(url))))
        except Exception as e:  # noqa: BLE001  開放資料掛了不影響每日掃描
            log.append(f"月營收（{m}）抓取失敗：{type(e).__name__}")
    if data:
        store.save_json("data/revenue.json", {"fetched": today, "data": data}, compact=True)
        log.append(f"月營收：{len(data)} 家")
        return data
    return cache.get("data", {})
