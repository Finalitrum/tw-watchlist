"""手動預覽：用已存的收盤資料，重做指定日期的每日推播（標示為測試），送到 Discord。
用法：python scanner/preview.py 20261223 20261224 20261225
休市日（沒有收盤資料）送一則說明，不送清單。紙上交易段落以「假設當天開始記帳」計算。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import notify  # noqa: E402
import paper  # noqa: E402
import store  # noqa: E402


def message_for(d, all_bars, names, market_of, b0050, watch):
    bars = {c: [x for x in b if x[0] <= d] for c, b in all_bars.items()}
    bars = {c: b for c, b in bars.items() if b}
    stocks, _, _ = build.compute_all(bars, names, market_of, d)
    signals = build.collect_signals(stocks, watch, d)
    st = paper.run(paper.new_state(d, b0050.get(d)), bars, [d], b0050)
    psum = paper.summary(st, names, bars)
    return signals, psum


def main(dates):
    b0050 = {}
    all_bars, names, market_of, _, stored = build.load_bars(extra=b0050)
    watch = store.load_json("config/watchlist.json", {"codes": []})["codes"]
    tag = "🧪【測試推播】這是照每日格式重做的範例，不是新訊號。"
    for d in dates:
        md = f"{d[:4]}/{int(d[4:6])}/{int(d[6:])}"
        if d not in stored:
            text = f"{tag}\n**臺股觀察清單：{md} 台股休市，沒有收盤資料**\n休市日不會推播；下一個交易日收盤後照常送出。"
            hook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
            if hook:
                print(d, "休市說明", notify._post(hook, {"content": text, "allowed_mentions": {"parse": []}}, {}))
            else:
                print(text)
            continue
        signals, psum = message_for(d, all_bars, names, market_of, b0050, watch)
        if os.environ.get("DISCORD_WEBHOOK_URL", "").strip():
            print(d, notify.send(d, signals, paper=psum, prefix=tag))
        else:
            print(notify.build_message(d, signals, psum, tag))


if __name__ == "__main__":
    main(sys.argv[1:])
