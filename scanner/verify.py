"""驗收用：印出指定股票的均線，並重跑指定日期的觀察清單訊號，結果寫進 GitHub Actions 的 Summary。

規格 v2 驗收：
- 2330、6223、2610 的 20/50/100/200MA 要和 TradingView 日線（不還原權息）比對，差異 ≤ 0.1%。
- 2026/12/23 應得 2610 新出場；2026/12/24 觀察清單應無新訊號。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import indicators as ind  # noqa: E402
import store  # noqa: E402

CHECK_CODES = ["2330", "6223", "2610"]
EXPECT = {"20261223": [("2610", "exit")], "20261224": []}


def main():
    bars, names, market_of, _, _ = build.load_bars()
    watch = store.load_json("config/watchlist.json", {"codes": []})["codes"]
    lines = ["## 驗收檢查", "", "### 均線（請與 TradingView 日線、不還原權息比對）", "",
             "| 代號 | 名稱 | 日期 | 收盤 | 20MA | 50MA | 100MA | 200MA |", "|---|---|---|---|---|---|---|---|"]
    for code in CHECK_CODES:
        if code not in bars:
            lines.append(f"| {code} | 無資料 | | | | | | |")
            continue
        r = ind.compute([x[:7] for x in bars[code]])[-1]
        f = lambda v: "—" if v is None else f"{v:,.2f}"
        lines.append(f"| {code} | {names[code]} | {r['date']} | {f(r['close'])} | {f(r['ma20'])} | {f(r['ma50'])} | {f(r['ma100'])} | {f(r['ma200'])} |")
    lines += ["", "### 訊號重跑", ""]
    all_ok = True
    for day, expected in EXPECT.items():
        got = []
        for code in watch:
            if code not in bars:
                continue
            for r in ind.compute([x[:7] for x in bars[code]]):
                if r["date"] == day and r["signal"]:
                    got.append((code, r["signal"]))
        if not any(r[0] == day for code in watch if code in bars for r in bars[code]):
            lines.append(f"- {day}：沒有這天的資料，無法核對")
            all_ok = False
            continue
        ok = sorted(got) == sorted(expected)
        all_ok &= ok
        lines.append(f"- {day}：預期 {expected or '無新訊號'}，實際 {got or '無新訊號'} → {'符合' if ok else '不符合'}")
    text = "\n".join(lines)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
