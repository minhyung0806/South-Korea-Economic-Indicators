"""Keyless official data adapters. Each returns (dated numeric Series, provenance)."""
import io, os, time
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import lru_cache
import pandas as pd
import requests

START='2014-01-01'
OECD='https://sdmx.oecd.org/public/rest/data/'

def get(url, **kwargs):
    r=requests.get(url,timeout=40,**kwargs)
    r.raise_for_status()
    return r

def csv(url,params=None,headers=None):
    return pd.read_csv(io.StringIO(get(url,params=params,headers=headers).text))

def series(df, freq):
    if df.empty: raise ValueError('No observations returned')
    dates=pd.PeriodIndex(df.TIME_PERIOD.astype(str),freq=freq).to_timestamp(how='end' if freq=='Q' else 'start').normalize()
    s=pd.Series(pd.to_numeric(df.OBS_VALUE,errors='coerce').values,index=dates).dropna().sort_index()
    if s.empty or s.index.has_duplicates: raise ValueError('Empty or ambiguous series; inspect provider dimensions')
    return s

def oecd(flow,key,start):
    return csv(OECD+flow+'/'+key, {'startPeriod':start,'format':'csvfile'})

def gdp():
    flow='OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,1.1'
    key='Q..KOR.S1..B1GQ......GY.'
    d=oecd(flow,key,'2014-Q1')
    return series(d,'Q'), 'OECD QNA · Korea real GDP YoY · '+key

def cpi(area):
    errors=[]; candidates=[]
    for flow in ['DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL','DSD_PRICES@DF_PRICES_ALL']:
        key=area+'.M.N.CPI.IX._T.N._Z'
        try:
            d=oecd('OECD.SDD.TPS,'+flow+',1.0',key,'2014-01')
            s=series(d,'M')
            if len(s.loc['2015':'2019'])!=60 or (s<=0).any(): raise ValueError('Missing benchmark or invalid CPI')
            candidates.append((s,'OECD · '+flow+' · '+key))
            # Prefer current classification if it has recent observations.
            if s.index[-1]>=pd.Timestamp.now().normalize().replace(day=1)-pd.DateOffset(months=3): return candidates[-1]
        except Exception as e: errors.append(str(e))
    if candidates: return max(candidates,key=lambda x:x[0].index[-1])
    raise ValueError('No complete OECD CPI series: '+'; '.join(errors)[:250])

def korean_cpi(): return cpi('KOR')
def foreign_cpi(pair): return cpi({'USD':'USA','JPY':'JPN','CNY':'CHN','EUR':'EA20'}[pair])

def rate():
    url='https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.KR'
    d=csv(url,{'startPeriod':START,'format':'csv'})
    return series(d,'D'),'BIS · WS_CBPOL D.KR · BOK policy rate'

def ecb(currency):
    key=f'D.{currency}.EUR.SP00.A'
    d=csv('https://data-api.ecb.europa.eu/service/data/EXR/'+key,{'startPeriod':START,'format':'csvdata'})
    s=series(d,'D')
    if (s<=0).any(): raise ValueError('Invalid FX observation')
    return s

def cross_rate(krw,foreign):
    d=pd.concat([krw,foreign],axis=1,join='inner').dropna()
    if d.empty or (d<=0).any().any(): raise ValueError('Invalid matched FX rates')
    return d.iloc[:,0]/d.iloc[:,1]

def fx(pair):
    krw=ecb('KRW')
    return (krw if pair=='EUR' else cross_rate(krw,ecb(pair))), 'ECB EXR · daily KRW/EUR'+('' if pair=='EUR' else ' divided by '+pair+'/EUR')

def trade():
    # OECD IMTS: retrieve Korea monthly USD series, then filter explicit dimensions.
    flow='OECD.SDD.TPS,DSD_IMTS@DF_IMTS,1.0'
    key='KOR....M.USD_EXC.N.'
    # Use broad query if dimension order differs; filter using named columns.
    filters={'REF_AREA':'KOR','COUNTERPART_AREA':'W','UNIT_MEASURE':'USD_EXC',
             'TRADE_FLOW':'TB','PRODUCT_TYPE':'C','ADJUSTMENT':'N',
             'TRANSFORMATION':'N','FREQ':'M'}
    try:
        d=oecd(flow,key,'2014-01')
        for k,v in filters.items(): d=d[d[k].astype(str)==v]
        s=series(d,'M')
        # USD observations may carry a scale multiplier.
        mult=pd.to_numeric(d['UNIT_MULT'],errors='raise') if 'UNIT_MULT' in d else pd.Series(0,index=d.index)
        d=d.copy(); d['OBS_VALUE']=pd.to_numeric(d.OBS_VALUE,errors='coerce')*10.0**mult/1e9
        return series(d,'M'),'OECD IMTS · Korea/world merchandise trade balance · NSA · USD billions'
    except (requests.RequestException, ValueError, KeyError):
        # Official Federal Reserve distribution of the identical OECD series.
        code='XTNTVA01KRM667N'
        d=csv('https://fred.stlouisfed.org/graph/fredgraph.csv',{'id':code,'cosd':START})
        d=d.rename(columns={d.columns[0]:'TIME_PERIOD',code:'OBS_VALUE'})
        d['OBS_VALUE']=pd.to_numeric(d.OBS_VALUE,errors='coerce')/1e9
        return series(d,'M'),'OECD IMTS via Federal Reserve FRED · XTNTVA01KRM667N · NSA · USD billions'
