import datetime as dt, gzip, json, math, random, os, sys
root = sys.argv[1]
random.seed(7)
names = {"2330":"台積電","2368":"金像電","2363":"矽統","2474":"可成","2887":"台新新光金","2324":"仁寶","2610":"中華航空","2353":"宏碁","3533":"嘉澤","3231":"緯創","2409":"友達","2327":"國巨","6515":"穎崴","2344":"華邦電","2408":"南亞科","2376":"技嘉","2303":"聯電","6669":"緯穎","3532":"台勝科","6223":"旺矽","6510":"精測","4991":"環宇-KY","6706":"惠特"}
tpex = {"6223","6510","4991","3532"}
extra = {f"{1200+i}": f"測試{i:02d}" for i in range(60)}
allc = {**names, **extra}
days = []; d = dt.date(2025, 11, 3)
while len(days) < 290:
    if d.weekday() < 5: days.append(d.strftime("%Y%m%d"))
    d += dt.timedelta(days=1)
paths = {}
for code in allc:
    p = random.uniform(20, 900); drift = random.uniform(-0.002, 0.004); vol = random.uniform(0.01, 0.025)
    seq = []
    for i in range(len(days)):
        p *= math.exp(drift + random.gauss(0, vol)); seq.append(round(p, 2))
    paths[code] = seq
for i, s in enumerate(days):
    for m in ("twse", "tpex"):
        rows = []
        for code, nm in allc.items():
            if (code in tpex) != (m == "tpex"): continue
            c = paths[code][i]; o = round(c * random.uniform(0.98, 1.02), 2)
            rows.append([code, nm, o, max(o, c) * 1.01, min(o, c) * 0.99, c, random.randint(2, 40) * 100000, c * random.randint(2, 40) * 100000, 1 if (code == "2887" and i == 200) else 0])
        day = {"date": s, "market": m, "rows": rows, "index": {"TAIEX": 20000 + 15 * i} if m == "twse" else {}}
        with gzip.open(os.path.join(root, "data", "raw", m, s + ".json.gz"), "wt", encoding="utf-8") as f: json.dump(day, f)
json.dump({days[-6]: {c: round(random.uniform(30, 80), 2) for c in allc}, days[-1]: {c: round(random.uniform(30, 80), 2) for c in allc}}, open(os.path.join(root, "data", "tdcc", "snapshots.json"), "w"))
json.dump({s: {c: [random.randint(-5, 5) * 100000, random.randint(-2, 2) * 50000, random.randint(-1, 1) * 30000] for c in allc} for s in days[-20:]}, open(os.path.join(root, "data", "inst", "inst.json"), "w"))
print(days[-1])
