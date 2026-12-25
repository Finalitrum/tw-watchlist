import sys, json; sys.path.insert(0,'/mnt/project-files/2026-12-25-tw-stock-watchlist/research')
import strategies as S, breakout_design as BD
name="跌破50MA｜10檔｜60日漲幅小的先"
out={}
for tag,path,(lo,hi) in [("設計期","/tmp/rd/repo/research-data/prices.csv.gz",BD.DESIGN),("重考期","/tmp/rd/repo/research-data/prices_2013_2021.csv.gz",BD.HOLDOUT)]:
    w,b=S.load(path); f=S.feats(w); dates=list(f['C'].index); g=S.mkt_ok(b,dates); hi=min(hi,dates[-1])
    kw=dict(BD.variants(f,g))[name]
    nogap=(f['O'].shift(-1)/f['C'] < 1.09)
    cases={"原設定":(kw['entry'],1),"成本加倍":(kw['entry'],2),"晚一天進場":(kw['entry'].shift(1,fill_value=False),1),"隔天開盤漲超過9%不買":(kw['entry']&nogap,1)}
    for c,(e,m) in cases.items():
        S.BUY, S.SELL = 0.001425*m, (0.001425+0.003)*m
        st,_=S.run_event(f,dates,e,kw['score'],kw['exit_fn'],kw['max_hold'],kw['slots'],lo,hi)
        out[f"{tag}｜{c}"]={k:st.get(k) for k in ('total','cagr','mdd','sharpe','trades')}; print(tag,c,out[f"{tag}｜{c}"],flush=True)
    S.BUY, S.SELL = 0.001425, 0.001425+0.003
json.dump(out,open('/tmp/stress.json','w'),ensure_ascii=False,indent=1,default=float)
