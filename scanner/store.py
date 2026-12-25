"""歷史資料存放：data/raw/{market}/YYYYMMDD.json.gz（只增不改），data/calendar.json 記非交易日。"""
import gzip
import json
import os

ROOT = os.environ.get("WATCHLIST_ROOT", os.path.join(os.path.dirname(__file__), ".."))


def path(*p):
    return os.path.join(ROOT, *p)


def save_day(day):
    d = path("data", "raw", day["market"])
    os.makedirs(d, exist_ok=True)
    with gzip.open(os.path.join(d, day["date"] + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(day, f, ensure_ascii=False, separators=(",", ":"))


def load_day(market, ymd):
    p = path("data", "raw", market, ymd + ".json.gz")
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def stored_dates(market):
    d = path("data", "raw", market)
    if not os.path.isdir(d):
        return []
    return sorted(x[:8] for x in os.listdir(d) if x.endswith(".json.gz"))


def load_json(rel, default):
    p = path(*rel.split("/"))
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_json(rel, obj, compact=False):
    p = path(*rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
