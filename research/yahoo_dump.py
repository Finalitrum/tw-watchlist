"""把 Yahoo 五年日線（全市場普通股＋0050＋加權指數）存成一個壓縮檔，給策略研究用。
欄位：code,date,open,high,low,close,adjclose,volume,mismatch
mismatch=1 表示該股和證交所官方資料重疊期間逐日收盤相符率 <95%，研究時預設排除。
"""
import argparse
import gzip
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import yahoo_backtest as yb  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, ".."))
    ap.add_argument("--out", default="/tmp/prices.csv.gz")
    ap.add_argument("--start", default=None, help="例 2013-06-01；給了就不用 5y")
    ap.add_argument("--end", default=None)
    ap.add_argument("--only", default="", help="只抓這些代號（逗號分隔，Yahoo 格式，例 0050.TW,^TWII）")
    a = ap.parse_args()
    official, market = yb.universe(a.root)
    tickers = [c + s for c, s in market.items()] + ["0050.TW", "^TWII"]
    if a.only:
        tickers = [t.strip() for t in a.only.split(",") if t.strip()]
    frames = yb.download(tickers, "5y", a.start, a.end)
    yahoo = {t.split(".")[0]: yb.to_bars(df) for t, df in frames.items() if t not in ("0050.TW", "^TWII")}
    # 舊年份和官方資料沒有重疊，無法逐日對帳；改由研究程式的壞報價過濾處理
    bad = set() if (a.start or a.only) else yb.check(official, {k: v for k, v in yahoo.items() if v})[1]
    n = 0
    with gzip.open(a.out, "wt", encoding="utf-8") as f:
        f.write("code,date,open,high,low,close,adjclose,volume,mismatch\n")
        for t, df in frames.items():
            code = "TAIEX" if t == "^TWII" else t.split(".")[0]
            for ts, r in df.iterrows():
                try:
                    vals = [float(r[k]) for k in ("Open", "High", "Low", "Close", "Adj Close", "Volume")]
                except (KeyError, ValueError, TypeError):
                    continue
                if vals[3] != vals[3] or vals[3] <= 0:
                    continue
                f.write(f"{code},{ts.strftime('%Y%m%d')},{vals[0]:.4f},{vals[1]:.4f},{vals[2]:.4f},{vals[3]:.4f},{vals[4]:.4f},{int(vals[5])},{1 if code in bad else 0}\n")
                n += 1
    print(f"寫出 {n} 列，{len(frames)} 檔，排除標記 {len(bad)} 檔 → {a.out}")


if __name__ == "__main__":
    main()
