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


def _p(x):
    return f"{x:,.2f}".rstrip("0").rstrip(".") if x is not None else "?"


def _rev(r):
    if not r or r.get("yoy") is None:
        return "月營收年增 未提供"
    ym = r.get("ym", "")
    m = f"{int(ym[-2:])}月" if len(ym) >= 2 and ym[-2:].isdigit() else ""
    return f"{m}營收年增 {r['yoy']:+.1f}%"


def paper_lines(p):
    """紙上交易：最推薦前 3－5 檔（附勝出原因）＋下個交易日買賣清單。p 為 paper.summary() 的結果。"""
    if not p:
        return []
    out = []
    top = p.get("top") or []
    n = p["candidates"]
    if not top:
        out.append("⭐ 今天沒有股票符合條件，不硬推。")
    else:
        out.append(f"⭐ **最推薦**（{n} 檔符合，挑前 {len(top)}）")
        for x in top:
            out.append(f"{x['rank']}. {x['name']}({x['code']}) {_p(x.get('close'))}｜60日{x.get('r60', 0):+.1f}%｜{_rev(x.get('rev'))}")
        out.append("勝出原因：創一年新高、站上50MA的股票裡，60日漲幅越小排越前（回測驗證過的排序）；營收只供參考，沒進回測。")
    buys, sells = p["next_buy"], p["next_sell"]
    out.append(f"📒 **紙上帳 下個交易日開盤**：買 {len(buys)}、賣 {len(sells)}")
    if buys:
        out.append("買：" + "、".join(f"{x['name']}({x['code']})" for x in buys))
    for x in sells:
        if "ma50" in x:
            out.append(f"賣 {x['name']}({x['code']}) {_p(x.get('close'))}｜跌破50MA {_p(x['ma50'])}（{x['d50']:+.1f}%）")
        else:
            out.append(f"賣 {x['name']}({x['code']})｜{x.get('note', '')}")
    out.append(f"帳上 {len(p['positions'])} 檔｜{_md(p['start'])}起 {p['ret']:+.1f}%" + (f"，0050 {p['ret_0050']:+.1f}%" if p.get("ret_0050") is not None else ""))
    return out


def has_paper_news(p):
    return bool(p and (p["next_buy"] or p["next_sell"]))


def build_message(data_date, signals, paper=None, prefix=""):
    lines = ([prefix] if prefix else []) + [f"**{_md(data_date)} 收盤**"]
    if signals:
        for s in signals:
            head = f"{s['name']}({s['code']}) {fmt_price(s['close'])}"
            if s["type"] == "entry":
                lines.append(f"🔴 觀察清單進場｜{head}｜均線正序、站上20MA；開盤超過 {fmt_price(s['max_chase'])} 就不追")
            else:
                lines.append(f"🟢 觀察清單出場｜{head}｜跌破50MA（距50MA {fmt_pct(s['dev50'])}）")
    else:
        lines.append("觀察清單：無新訊號")
    pl = paper_lines(paper)
    if pl:
        lines += [""] + pl
    lines.append("非投資建議，工具不下單。")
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
