"""通知：有 DISCORD_WEBHOOK_URL 就送 Discord，沒有就在 GitHub 開 Issue（GitHub 會寄信給 repo 擁有者）。"""
import json
import os
import urllib.request


def fmt_price(x):
    return "未提供" if x is None else f"{x:,.2f}"


def fmt_pct(x):
    return "未提供" if x is None else f"{x:+.2f}%"


def _md(d):
    return f"{int(d[4:6])}/{int(d[6:])}"


def paper_lines(p):
    """紙上交易段落；p 為 paper.summary() 的結果。"""
    if not p:
        return []
    names = lambda xs: "、".join(f"{x['name']}({x['code']})" for x in xs) or "無"  # noqa: E731
    head = f"📒 **紙上交易**（突破一年新高策略，不下單）｜{_md(p['start'])}起 {p['ret']:+.2f}%"
    if p.get("ret_0050") is not None:
        head += f"，同期0050 {p['ret_0050']:+.2f}%"
    out = [head, f"下個交易日開盤買：{names(p['next_buy'])}", f"下個交易日開盤賣：{names(p['next_sell'])}",
           f"目前持有 {len(p['positions'])} 檔；今天符合條件 {p['candidates']} 檔，空位不夠時60日漲幅小的先買。"]
    a = p.get("alt20")
    if a:
        out.append(f"對照帳（同規則、20檔）：{_md(a['start'])}起 {a['ret']:+.2f}%")
    return out


def has_paper_news(p):
    return bool(p and (p["next_buy"] or p["next_sell"]))


def build_message(data_date, signals, paper=None, prefix=""):
    d = f"{data_date[:4]}/{int(data_date[4:6])}/{int(data_date[6:])}"
    head = f"**臺股觀察清單：{d} 收盤有 {len(signals)} 個新訊號**" if signals else f"**臺股觀察清單：{d} 收盤，觀察清單沒有新訊號**"
    lines = ([prefix] if prefix else []) + [head, ""]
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
    pl = paper_lines(paper)
    if pl:
        lines += pl + [""]
    lines.append("訊號依收盤價計算，非投資建議；工具不會下單。")
    return "\n".join(lines).strip()


def _post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "tw-watchlist-bot/1.0", **headers},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


def send(data_date, signals, env=None, poster=_post, paper=None, prefix=""):
    """回傳 (管道, 是否成功)。觀察清單沒訊號、紙上交易也沒有買賣就不送。"""
    env = env if env is not None else os.environ
    if not signals and not has_paper_news(paper):
        return ("none", True)
    text = build_message(data_date, signals, paper, prefix)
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
