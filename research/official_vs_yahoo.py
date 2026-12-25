# 為什麼官方版和 Yahoo 版差這麼多：同一個 Yahoo 回測引擎，只用官方資料也有的股票、且排除 Yahoo 對帳不合的股票
import sys, json; sys.path.insert(0,'/mnt/project-files/2026-12-25-tw-stock-watchlist/research'); sys.path.insert(0,'/home/claude/tw-watchlist/scanner')
import stress2 as T, strategies as S, numpy as np, pandas as pd, build
w,b,f,dates=T.setup('/tmp/rd/repo/research-data/prices.csv.gz')
bars,_,_,_,_=build.load_bars(keep=100000)
common=[c for c in f['C'].columns if c in bars]
print('yahoo universe',f['C'].shape[1],'official',len(bars),'common',len(common))
# noise distribution on yahoo for the same window
rng=np.random.default_rng(3); tots=[]
for _ in range(20):
    sc=-f['ret60']+pd.DataFrame(rng.normal(0,0.02,f['C'].shape),index=f['C'].index,columns=f['C'].columns)
    st,_=T.run(f,dates,'20230901','20261224',score=sc); tots.append(st['total'])
print('yahoo noise 2023/9-: p10',np.percentile(tots,10),'med',np.median(tots),'p90',np.percentile(tots,90),'min',min(tots))
