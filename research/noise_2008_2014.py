import sys,json; sys.path.insert(0,'/mnt/project-files/2026-12-25-tw-stock-watchlist/research')
import stress2 as T, numpy as np, pandas as pd, strategies as S
w,b,f,dates=T.setup('/tmp/p0614.csv.gz'); rng=np.random.default_rng(5); out={}
for sl in (10,20):
    tots=[];mdds=[]
    for _ in range(30):
        sc=-f['ret60']+pd.DataFrame(rng.normal(0,0.02,f['C'].shape),index=f['C'].index,columns=f['C'].columns)
        st,_=T.run(f,dates,'20080101','20141231',slots=sl,score=sc); tots.append(st['total']); mdds.append(st['mdd'])
    out[f'{sl}檔']={'p10':float(np.percentile(tots,10)),'中位':float(np.median(tots)),'p90':float(np.percentile(tots,90)),'最差':float(min(tots)),'回撤中位':float(np.median(mdds))}
    print(sl,out[f'{sl}檔'],flush=True)
json.dump(out,open('/tmp/noise08.json','w'),ensure_ascii=False,indent=1)
