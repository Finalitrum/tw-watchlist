import json, sys; sys.path.insert(0,'/mnt/project-files/2026-12-25-tw-stock-watchlist/research')
import stress2 as T, strategies as S
w,b,f,dates=T.setup('/tmp/p0614.csv.gz'); res={}
for lo,hi in [("20080101","20141231"),("20090102","20141231")]:
    r={"加權指數(不含息)":S.stats(b["TAIEX"]["close"].reindex([d for d in dates if lo<=d<=hi]).ffill())}
    if lo>="20090102": r["0050(含息)"]=T.b0050(b,dates,lo,hi)
    for sl in (10,20):
        st,eq=T.run(f,dates,lo,hi,slots=sl); r[f"{sl}檔"]=st
    t=b["TAIEX"]["close"]; e=b["0050"]["adjclose"]
    st,eq=T.run(f,dates,lo,hi,slots=10)
    r["逐年"]={y:{"策略10檔":round((eq[[d for d in eq.index if d[:4]==y]].iloc[-1]/eq[[d for d in eq.index if d[:4]==y]].iloc[0]-1)*100,1),
               "加權":round((t[[d for d in t.index if d[:4]==y]].iloc[-1]/t[[d for d in t.index if d[:4]==y]].iloc[0]-1)*100,1)} for y in sorted({d[:4] for d in eq.index})}
    res[f"{lo}-{hi}"]=r
print(json.dumps(res,ensure_ascii=False,default=float,indent=1)); json.dump(res,open('/tmp/holdout3.json','w'),ensure_ascii=False,indent=1,default=float)
