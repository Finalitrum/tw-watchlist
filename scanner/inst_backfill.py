"""研究用：補三大法人歷史（上市 T86、上櫃 insti），存 data/inst_hist/YYYYMMDD.json.gz，只新增不改。
每檔存 [外資, 投信, 自營] 買賣超股數。從新到舊補；時間用完就停（下次接著補）。
"""
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources  # noqa: E402
import store  # noqa: E402

BUDGET = int(os.environ.get("TIME_BUDGET_SEC", 1800))


def main():
    t0 = time.time()
    dates = sorted(set(store.stored_dates("twse")) | set(store.stored_dates("tpex")), reverse=True)
    d = store.path("data", "inst_hist")
    os.makedirs(d, exist_ok=True)
    have = {x[:8] for x in os.listdir(d)}
    done = fail = 0
    for s in dates:
        if s in have:
            continue
        if time.time() - t0 > BUDGET:
            print(f"時間用滿：本段補了 {done} 天，失敗 {fail} 天")
            return 0
        day, ok = {}, True
        for fn in (sources.fetch_twse_inst, sources.fetch_tpex_inst):
            try:
                part = fn(s)
                if part:
                    day.update(part)
            except sources.FetchError as e:
                ok = False
                print(s, "抓取失敗", type(e).__name__)
        if day:
            with gzip.open(os.path.join(d, s + ".json.gz"), "wt", encoding="utf-8") as f:
                json.dump(day, f, separators=(",", ":"))
            done += 1
        else:
            fail += 1
    print(f"全部補完：本段補了 {done} 天，失敗 {fail} 天")
    return 0


if __name__ == "__main__":
    sys.exit(main())
