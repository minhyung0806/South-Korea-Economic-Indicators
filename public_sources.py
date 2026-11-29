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
    url='https://stats.bis.org/api/v1/data/BIS,WS_CBPOL,1.0/D.KR'
    d=csv(url,{'startPeriod':START},{'Accept':'text/csv'})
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
    # Preview endpoint. Batch months by year; public API may reject multi-period requests.
    cutoff=pd.Timestamp(datetime.now(ZoneInfo('Asia/Seoul')).date()).replace(day=1)-pd.Timedelta(days=1)
    months=pd.period_range('2014-01',cutoff,freq='M')
    rows=[]
    url='https://comtradeapi.un.org/public/v1/preview/C/M/HS'
    def fetch(periods):
        j=get(url,params={'period':','.join(periods),'reporterCode':'410','partnerCode':'0','partner2Code':'0','cmdCode':'TOTAL','flowCode':'X,M','customsCode':'C00','motCode':'0','maxRecords':500}).json()
        if not isinstance(j.get('data'),list): raise ValueError('Unexpected Comtrade response')
        return j['data']
    for y in sorted(set(months.year)):
        periods=[p.strftime('%Y%m') for p in months if p.year==y]
        batch=fetch(periods)
        # Refuse silent truncation for historical years.
        if y<cutoff.year and len({str(r['period']) for r in batch})!=len(periods):
            raise ValueError('Comtrade preview did not return all historical months; public endpoint may restrict batch queries')
        rows.extend(batch)
        time.sleep(0.5)
    d=pd.DataFrame(rows)
    if d.empty: raise ValueError('No trade observations')
    d=d[(d.reporterCode.astype(str)=='410')&(d.partnerCode.astype(str)=='0')&(d.cmdCode.astype(str)=='TOTAL')&d.flowCode.isin(['X','M'])]
    d['primaryValue']=pd.to_numeric(d.primaryValue,errors='coerce')
    p=d.pivot(index='period',columns='flowCode',values='primaryValue').dropna(subset=['X','M'])
    s=(p.X-p.M)/1e9; s.index=pd.to_datetime(s.index.astype(str),format='%Y%m')
    if s.empty: raise ValueError('No matched trade observations')
    return s.sort_index(),'UN Comtrade · Korea reporter 410 · World · TOTAL · exports minus imports (USD billions)'
