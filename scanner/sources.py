"""抓證交所／櫃買中心／集保公開資料，並轉成統一格式。

統一格式（每個交易日一份）：
  {"date": "YYYYMMDD", "market": "twse"|"tpex",
   "rows": [[code, name, open, high, low, close, volume_shares, value, ex_flag], ...],
   "index": {"TAIEX": 37271.13}}   # 只有上市有
沒成交的股票 open/high/low/close 為 None。ex_flag=1 表示當日除權息或無比價。
"""
import csv
import io
import json
import re
import time
import urllib.request

UA = "Mozilla/5.0 (compatible; tw-watchlist-bot/1.0)"
REQUEST_GAP = 3.5          # 每次請求間隔秒數，避免被封
_last_request = [0.0]

TWSE_QUOTES = "https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&date={ymd}&type=ALLBUT0999"
TWSE_INST = "https://www.twse.com.tw/rwd/zh/fund/T86?date={ymd}&selectType=ALLBUT0999&response=json"
TPEX_QUOTES = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={y}%2F{m}%2F{d}&type=EW&response=json"
TPEX_INST = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={y}%2F{m}%2F{d}&response=json"
TDCC_DIST = "https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"


class FetchError(Exception):
    pass


def http_get(url, retries=3, timeout=40):
    err = None
    for attempt in range(retries):
        wait = REQUEST_GAP - (time.time() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        _last_request[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/csv,*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # 網路錯誤、5xx
            err = e
            time.sleep(5 * (attempt + 1))
    raise FetchError(f"{url} -> {err}")


def num(s):
    """'1,234.50' -> 1234.5；'--'、'----'、'' -> None。"""
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    if s in ("", "--", "---", "----", "X", "除權", "除息", "除權息"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", str(s)).strip()


# ---------- 上市 ----------

def parse_twse_quotes(payload, ymd):
    data = json.loads(payload) if isinstance(payload, (bytes, str)) else payload
    if data.get("stat") not in (None, "OK") and "tables" not in data:
        return None
    tables = data.get("tables")
    if not tables:  # 舊格式 data9/fields9
        if "data9" in data:
            tables = [{"title": "每日收盤行情", "fields": data.get("fields9"), "data": data.get("data9")}]
        else:
            return None
    quote_table = next((t for t in tables if "每日收盤行情" in (t.get("title") or "")), None)
    if not quote_table or not quote_table.get("data"):
        return None
    f = [x.strip() for x in quote_table["fields"]]
    ix = {name: f.index(name) for name in ("證券代號", "證券名稱", "成交股數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)")}
    rows = []
    for r in quote_table["data"]:
        sign = strip_tags(r[ix["漲跌(+/-)"]])
        rows.append([
            r[ix["證券代號"]].strip(), r[ix["證券名稱"]].strip(),
            num(r[ix["開盤價"]]), num(r[ix["最高價"]]), num(r[ix["最低價"]]), num(r[ix["收盤價"]]),
            num(r[ix["成交股數"]]) or 0, num(r[ix["成交金額"]]) or 0,
            1 if sign == "X" else 0,
        ])
    index = {}
    for t in tables:
        if "價格指數" in (t.get("title") or "") and t.get("data"):
            for r in t["data"]:
                if r[0].strip() == "發行量加權股價指數":
                    index["TAIEX"] = num(r[1])
    return {"date": ymd, "market": "twse", "rows": rows, "index": index}


def parse_twse_inst(payload):
    data = json.loads(payload) if isinstance(payload, (bytes, str)) else payload
    if data.get("stat") != "OK" or not data.get("data"):
        return None
    f = [x.strip() for x in data["fields"]]
    i_code = f.index("證券代號")
    i_foreign = next(i for i, x in enumerate(f) if x.startswith("外陸資買賣超股數"))
    i_trust = f.index("投信買賣超股數")
    i_dealer = f.index("自營商買賣超股數")
    out = {}
    for r in data["data"]:
        out[r[i_code].strip()] = [num(r[i_foreign]) or 0, num(r[i_trust]) or 0, num(r[i_dealer]) or 0]
    return out


# ---------- 上櫃 ----------

def _roc_to_ymd(s):
    y, m, d = s.split("/")
    return f"{int(y) + 1911:04d}{int(m):02d}{int(d):02d}"


def parse_tpex_quotes(payload, ymd):
    data = json.loads(payload) if isinstance(payload, (bytes, str)) else payload
    tables = data.get("tables") or []
    if not tables or not tables[0].get("data"):
        return None
    t = tables[0]
    if t.get("date") and _roc_to_ymd(t["date"]) != ymd:
        return None  # 櫃買回了別天的資料（非交易日）
    f = [x.replace("<br>", "").strip() for x in t["fields"]]

    def find(prefix):
        return next(i for i, x in enumerate(f) if x.startswith(prefix))
    ix = {k: find(k) for k in ("代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "成交股數", "成交金額")}
    rows = []
    for r in t["data"]:
        chg = str(r[ix["漲跌"]])
        rows.append([
            r[ix["代號"]].strip(), r[ix["名稱"]].strip(),
            num(r[ix["開盤"]]), num(r[ix["最高"]]), num(r[ix["最低"]]), num(r[ix["收盤"]]),
            num(r[ix["成交股數"]]) or 0, num(r[ix["成交金額"]]) or 0,
            1 if ("除" in chg) else 0,
        ])
    return {"date": ymd, "market": "tpex", "rows": rows, "index": {}}


def parse_tpex_inst(payload, ymd):
    data = json.loads(payload) if isinstance(payload, (bytes, str)) else payload
    tables = data.get("tables") or []
    if not tables or not tables[0].get("data"):
        return None
    t = tables[0]
    if t.get("date") and _roc_to_ymd(t["date"]) != ymd:
        return None
    f = [x.replace("<br>", "").strip() for x in t["fields"]]
    # 櫃買欄位：代號、名稱、外資及陸資(不含外資自營商)買進/賣出/買賣超 ... 投信 ... 自營商 ... 三大法人買賣超合計
    try:
        i_code = 0
        i_foreign = next(i for i, x in enumerate(f) if "外資" in x and "買賣超" in x)
        i_trust = next(i for i, x in enumerate(f) if x.startswith("投信") and "買賣超" in x)
        i_dealer = next(i for i, x in enumerate(f) if x.startswith("自營商") and "買賣超" in x)
    except StopIteration:
        return None
    out = {}
    for r in t["data"]:
        out[str(r[i_code]).strip()] = [num(r[i_foreign]) or 0, num(r[i_trust]) or 0, num(r[i_dealer]) or 0]
    return out


# ---------- 集保股權分散 ----------

def parse_tdcc(payload):
    """回傳 (資料日期, {code: 持股1,000張以上的比例%})。第15級＝1,000,001股以上。"""
    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        return None, {}
    out, date = {}, None
    for r in reader:
        if len(r) < 6:
            continue
        date = r[0].strip()
        code, level = r[1].strip(), r[2].strip()
        if level == "15":
            out[code] = num(r[5])
    return date, out


# ---------- 抓取包裝 ----------

def _safe(parse, *args):
    """回應不是 JSON（例如被限流時的網頁）就當成抓取失敗，不讓整個排程當掉。"""
    try:
        return parse(*args)
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise FetchError(f"回應格式不對：{type(e).__name__}")


def fetch_twse(ymd):
    return _safe(parse_twse_quotes, http_get(TWSE_QUOTES.format(ymd=ymd)), ymd)


def fetch_tpex(ymd):
    return _safe(parse_tpex_quotes, http_get(TPEX_QUOTES.format(y=ymd[:4], m=ymd[4:6], d=ymd[6:])), ymd)


def fetch_twse_inst(ymd):
    return _safe(parse_twse_inst, http_get(TWSE_INST.format(ymd=ymd)))


def fetch_tpex_inst(ymd):
    return _safe(parse_tpex_inst, http_get(TPEX_INST.format(y=ymd[:4], m=ymd[4:6], d=ymd[6:])), ymd)


def fetch_tdcc():
    return _safe(parse_tdcc, http_get(TDCC_DIST))
