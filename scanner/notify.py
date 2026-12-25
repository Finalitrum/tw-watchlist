"""通知：有 DISCORD_WEBHOOK_URL 就送 Discord，沒有就在 GitHub 開 Issue（GitHub 會寄信給 repo 擁有者）。"""
import json
import os
import urllib.request


def fmt_price(x):
    return "未提供" if x is None else f"{x:,.2f}"


def fmt_pct(x):
    return "未提供" if x is None else f"{x:+.2f}%"


def build_message(data_date, signals):
    d = f"{data_date[:4]}/{int(data_date[4:6])}/{int(data_date[6:])}"
    lines = [f"**臺股觀察清單：{d} 收盤有 {len(signals)} 個新訊號**", ""]
    for s in signals:
        head = f"{s['name']}({s['code']})"
        if s["type"] == "entry":
            lines.append(f"🔴 新進場｜{head}｜收盤 {fmt_price(s['close'])}")
            lines.append(f"距20MA {fmt_pct(s['dev20'])}｜距50MA {fmt_pct(s['dev50'])}")
            lines.append(f"隔天開盤執行；開盤高於最高可追價 {fmt_price(s['max_chase'])}（20MA×1.08）就跳過，等回測。")
        else:
            lines.append(f"🟢 新出場｜{head}｜收盤 {fmt_price(s['close'])}")
            lines.append(f"距20MA {fmt_pct(s['dev20'])}｜距50MA {fmt_pct(s['dev50'])}")
            lines.append("收盤跌破50MA。若有持有才執行，隔天開盤出場。")
        lines.append("")
    lines.append("訊號依收盤價計算，非投資建議；工具不會下單。")
    return "\n".join(lines).strip()


def _post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "tw-watchlist-bot/1.0", **headers},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


def send(data_date, signals, env=None, poster=_post):
    """回傳 (管道, 是否成功)。沒有訊號就不送。"""
    env = env if env is not None else os.environ
    if not signals:
        return ("none", True)
    text = build_message(data_date, signals)
    hook = env.get("DISCORD_WEBHOOK_URL", "").strip()
    if hook:
        # Discord 單則訊息上限 2000 字，超過就切段
        chunks, cur = [], ""
        for line in text.split("\n"):
            if len(cur) + len(line) + 1 > 1900:
                chunks.append(cur)
                cur = ""
            cur += line + "\n"
        chunks.append(cur)
        ok = True
        for c in chunks:
            try:
                status = poster(hook, {"content": c, "allowed_mentions": {"parse": []}}, {})
                ok = ok and 200 <= status < 300
            except Exception as e:
                print("Discord 通知失敗：", type(e).__name__)
                ok = False
        if ok:
            return ("discord", True)
    token, repo = env.get("GITHUB_TOKEN"), env.get("GITHUB_REPOSITORY")
    if token and repo:
        d = f"{data_date[:4]}/{int(data_date[4:6])}/{int(data_date[6:])}"
        try:
            status = poster(f"https://api.github.com/repos/{repo}/issues",
                            {"title": f"{d} 新訊號 {len(signals)} 個", "body": text},
                            {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
            return ("github-issue", 200 <= status < 300)
        except Exception as e:
            print("GitHub Issue 建立失敗：", type(e).__name__)
            return ("github-issue", False)
    print(text)
    return ("stdout", False)
