import os, json, io, re, concurrent.futures as cf
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import xml.etree.ElementTree as ET
ROOT=Path(__file__).parent; SNAP=ROOT/'snapshot.json'
START='201401'; TODAY=lambda: datetime.now(ZoneInfo('Asia/Seoul'))
PAIRS=['USD','JPY','CNY','EUR']
from public_sources import gdp, rate, fx, korean_cpi, trade, foreign_cpi
def rer(fx,kr,foreign):
    # Use complete calendar months only, no CPI interpolation.
    m=fx.resample('MS').mean(); cutoff=TODAY().replace(day=1).date(); m=m[m.index.date<cutoff]
    q=pd.concat([m,foreign,kr],axis=1,join='inner').dropna(); q.columns=['S','foreign_CPI','Korea_CPI']; raw=q.S*q.foreign_CPI/q.Korea_CPI
    base=raw.loc['2015':'2019'];
    if len(base)!=60 or (q<=0).any().any(): raise ValueError('RER needs 60 positive benchmark months')
    return raw/base.mean()*100,q.assign(raw_RER=raw)
def pack(s,source):
    return {'source':source,'refresh':datetime.now(timezone.utc).isoformat(),'data':{d.strftime('%Y-%m-%d'):float(v) for d,v in s.items()}}
def unpack(x): return pd.Series(x['data'],dtype=float).rename_axis('date').set_axis(pd.to_datetime(list(x['data'])))
def refresh():
    old=json.loads(SNAP.read_text()) if SNAP.exists() else {'series':{}}; out=old['series'].copy(); errors={}
    jobs={'GDP':gdp,'Trade':trade,'Rate':rate,'Korea CPI':korean_cpi,**{'FX '+p:lambda p=p:fx(p) for p in PAIRS},**{'CPI '+p:lambda p=p:foreign_cpi(p) for p in PAIRS}}
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        futures={pool.submit(f):n for n,f in jobs.items()}
        for f in cf.as_completed(futures):
            n=futures[f]
            try:
                s,src=f.result(); out[n]=pack(s,src)
            except Exception as e: errors[n]=type(e).__name__+': '+('Request failed; check network and endpoint' if isinstance(e, requests.RequestException) else str(e)[:300])
    for p in PAIRS:
        deps=['FX '+p,'Korea CPI','CPI '+p]
        try:
            if any(n in errors for n in deps): raise ValueError('Input refresh failed; preserving prior RER')
            s,q=rer(*(unpack(out[n]) for n in deps)); out['RER '+p]=pack(s,' + '.join(out[n]['source'] for n in deps)); out['RER '+p]['inputs']=q.reset_index().rename(columns={'index':'date'}).assign(date=lambda d:d.date.astype(str)).to_dict('records')
        except Exception as e: errors['RER '+p]=str(e)
    result={'series':out,'errors':errors,'last_attempt':datetime.now(timezone.utc).isoformat(),'last_success':old.get('last_success') if errors else datetime.now(timezone.utc).isoformat()}
    tmp=SNAP.with_suffix('.tmp'); tmp.write_text(json.dumps(result,ensure_ascii=False)); tmp.replace(SNAP); return result
if __name__=='__main__':
    x=refresh(); print('Failed series:',list(x['errors'])); print('Last complete refresh:',x['last_success'])
