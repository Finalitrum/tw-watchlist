"""對帳：用官方資料（data/raw）跑紙上交易程式回放，和 Yahoo 資料跑的回測引擎比進場訊號與報酬。"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scanner")); sys.path.insert(0, HERE)
import build, paper  # noqa
import strategies as S  # noqa

def main(ydata, start, out):
    b0050 = {}
    bars, names, _, _, dates = build.load_bars(keep=100000, extra=b0050)
    st = paper.run(paper.new_state(start, b0050.get(start) or b0050[min(d for d in b0050 if d >= start)]), bars, dates, b0050)
    sm = paper.summary(st, names, bars)
    idx = paper.index_bars(bars)
    off = set()
    for code, ix in idx.items():
        for d, k in ix.items():
            if d >= start and paper._sig(bars[code], k)[0]:
                off.add((code, d))
    w, bench = S.load(ydata); f = S.feats(w)
    C = f["C"]; E = (f["val20"] >= 1e8) & (C >= f["hi250"]) & (C > f["ma50"])
    yh = {(c, d) for d, row in E[E.index >= start].iterrows() for c in row.index[row.values]}
    common_codes = set(C.columns) & set(bars)
    off_c = {x for x in off if x[0] in common_codes}; yh_c = {x for x in yh if x[0] in common_codes}
    dates_y = list(C.index)
    ex = {d: (lambda i, j, dd, Cv=C.values, m=f["ma50"].values: Cv[i, j] < m[i, j]) for d in [0]}[0]
    yst, _ = S.run_event(f, dates_y, E, -f["ret60"], ex, 0, 10, start, dates_y[-1])
    res = {"start": start, "official": {k: sm[k] for k in ("ret", "ret_0050", "closed", "win")},
           "yahoo_engine": yst, "signals_official": len(off_c), "signals_yahoo": len(yh_c),
           "both": len(off_c & yh_c), "only_official": sorted(off_c - yh_c)[:30], "only_yahoo": sorted(yh_c - off_c)[:30]}
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=1, default=float)
    print(json.dumps({k: v for k, v in res.items() if not k.startswith("only")}, ensure_ascii=False, default=float))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
