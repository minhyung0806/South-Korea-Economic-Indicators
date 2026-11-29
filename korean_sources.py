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
def key(n):
    v=os.getenv(n)
    if not v: raise ValueError(f'Set {n} in environment or Streamlit secrets')
    return v
def get(url,**kwargs):
    r=requests.get(url,timeout=45,**kwargs); r.raise_for_status(); return r

def ecos_meta(table):
    j=get(f'https://ecos.bok.or.kr/api/StatisticItemList/{key("ECOS_KEY")}/json/kr/1/10000/{table}').json()
    return j['StatisticItemList']['row']
def choose(table,cycle,pattern,override):
    rows=[r for r in ecos_meta(table) if r['CYCLE']==cycle and re.search(pattern,r['ITEM_NAME'],re.I)]
    if os.getenv(override): rows=[r for r in ecos_meta(table) if r['CYCLE']==cycle and r['ITEM_CODE']==os.getenv(override)]
    if len(rows)!=1: raise ValueError(f'{table}: ambiguous/missing item for {override}; inspect ECOS metadata: '+str([(r['ITEM_CODE'],r['ITEM_NAME']) for r in rows]))
    return rows[0]
def ecos(table,cycle,item):
    now=TODAY(); end={'D':now.strftime('%Y%m%d'),'Q':f'{now.year}Q{(now.month-1)//3+1}','M':now.strftime('%Y%m')}[cycle]; start={'D':'20140101','Q':'2014Q1','M':START}[cycle]
    base=f'https://ecos.bok.or.kr/api/StatisticSearch/{key("ECOS_KEY")}/json/kr'
    rows=[]; offset=1
    while True:
        j=get(f'{base}/{offset}/{offset+999}/{table}/{cycle}/{start}/{end}/{item}').json()['StatisticSearch']; rows+=j['row']; offset+=len(j['row'])
        if offset>int(j['list_total_count']): break
    dates=[pd.Period(r['TIME'],freq='Q').end_time.normalize() if cycle=='Q' else pd.to_datetime(r['TIME'],format='%Y%m%d' if cycle=='D' else '%Y%m') for r in rows]
    return clean(pd.Series([r['DATA_VALUE'] for r in rows],index=dates)),rows[0]['UNIT_NAME'],rows[0]['ITEM_NAME1']
def clean(s):
    s=pd.to_numeric(s,errors='coerce').dropna().sort_index(); s.index=pd.DatetimeIndex(s.index)
    if s.empty or s.index.has_duplicates: raise ValueError('Empty or duplicate observations')
    return s

def gdp():
    table=os.getenv('GDP_TABLE','200Y102'); item=os.getenv('GDP_ITEM','10211'); s,u,n=ecos(table,'Q',item)
    if '%' not in u or not ('전년' in n or '전년' in str([r for r in ecos_meta(table) if r['ITEM_CODE']==item])): raise ValueError('Confirm GDP item is real YoY growth in ECOS metadata')
    return s, f'BOK ECOS {table}/{item} · {n} · {u}'

def rate():
    s,u,n=ecos('722Y001','D','0101000'); return s,'BOK ECOS 722Y001/0101000 · '+n
def fx(pair):
    pattern={'USD':r'원/미국달러.*매매기준율','JPY':r'원/일본엔.*','CNY':r'원/중국위안.*','EUR':r'원/유로.*'}[pair]
    r=choose('731Y001','D',r'(?!)','FX_'+pair+'_ITEM') if os.getenv('FX_'+pair+'_ITEM') else next(r for r in ecos_meta('731Y001') if r['CYCLE']=='D' and r['ITEM_CODE']=={'USD':'0000001','JPY':'0000002','EUR':'0000003','CNY':'0000053'}[pair]); s,u,n=ecos('731Y001','D',r['ITEM_CODE']);
    if pair=='JPY':
        if '100' in u or '100' in n or '100' in r['ITEM_NAME']: s=s/100
        else: raise ValueError('JPY unit needs confirmation: '+u+' '+n)
    return s,f'BOK ECOS 731Y001/{r["ITEM_CODE"]} · {n} · input {u}'
def korean_cpi():
    j=get('https://kosis.kr/openapi/Param/statisticsParameterData.do',params=dict(method='getList',apiKey=key('KOSIS_KEY'),orgId='101',tblId=os.getenv('KOSIS_TABLE','DT_1J22003'),itmId='T',objL1='ALL',objL2='',objL3='',objL4='',objL5='',objL6='',objL7='',objL8='',format='json',jsonVD='Y',prdSe='M',startPrdDe=START,endPrdDe=TODAY().strftime('%Y%m'))).json()
    if not isinstance(j,list): raise ValueError('KOSIS response error')
    rows=[r for r in j if r.get('C1_NM') in ('전국','전국계') or r.get('C1_NM_ENG') in ('Nationwide','Whole country','Total')]
    return clean(pd.Series([r['DT'] for r in rows],index=pd.to_datetime([r['PRD_DE'] for r in rows],format='%Y%m'))),'KOSIS 101/'+os.getenv('KOSIS_TABLE','DT_1J22003')+' · national all-items CPI'
def trade():
    rows=[]
    for y in range(2014,TODAY().year+1):
        end=min(f'{y}12', (TODAY().replace(day=1)-pd.Timedelta(days=1)).strftime('%Y%m'))
        if end<f'{y}01': continue
        x=ET.fromstring(get('https://apis.data.go.kr/1220000/Newtrade/getNewtradeList',params={'serviceKey':key('KCS_KEY'),'strtYymm':f'{y}01','endYymm':end}).content)
        for item in x.findall('.//item'):
            d={c.tag:c.text for c in item}; period=re.sub(r'\D','',d.get('year',''))
            if len(period)==6: rows.append((pd.to_datetime(period,format='%Y%m'),float(d['expDlr'].replace(',','')),float(d['impDlr'].replace(',',''))))
    if not rows: raise ValueError('No KCS monthly observations')
    # KCS API monetary amounts in USD; verify against portal before submission.
    df=pd.DataFrame(rows,columns=['date','exports','imports']).set_index('date'); scale=float(os.getenv('KCS_DIVISOR','1000000000'))
    return clean((df.exports-df.imports)/scale),'Korea Customs Service 15102108 · exports FOB minus imports CIF'
def foreign_cpi(pair):
    if pair=='USD':
        rows=[]
        for y in range(2014,TODAY().year+1,10):
            r=requests.post('https://api.bls.gov/publicAPI/v2/timeseries/data/',json={'seriesid':['CUUR0000SA0'],'startyear':str(y),'endyear':str(min(y+9,TODAY().year))},timeout=45); r.raise_for_status(); j=r.json()
            if j['status']!='REQUEST_SUCCEEDED': raise ValueError('BLS request failed')
            rows.extend(j['Results']['series'][0]['data'])
        rows=[r for r in rows if r['period']!='M13']; return clean(pd.Series([r['value'] for r in rows],index=pd.to_datetime([r['year']+r['period'][1:] for r in rows],format='%Y%m'))),'US BLS CUUR0000SA0'
    # Official IMF dissemination of national agency CPI, not commercial data.
    country=os.getenv('IMF_'+pair+'_AREA',{'JPY':'JPN','CNY':'CHN','EUR':'XEA'}[pair]); flow=os.getenv('IMF_FLOW','IMF.STA,CPI,5.0.0')
    url=f'https://api.imf.org/external/sdmx/3.0/data/dataflow/{flow.replace(",","/")}/{country}.CPI._T.IX.M'
    # Allow exact official portal SDMX CSV URL override if API version or area changes.
    url=os.getenv('IMF_'+pair+'_URL',url)
    r=get(url,headers={'Accept':'application/vnd.sdmx.data+csv;version=2.0.0'},params={'startPeriod':'2014-01'})
    df=pd.read_csv(io.StringIO(r.text)); return clean(pd.Series(df.OBS_VALUE.values,index=pd.to_datetime(df.TIME_PERIOD))),'IMF official CPI dissemination · '+country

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
            except Exception as e: errors[n]=type(e).__name__+': '+('Request failed; check credentials, network and endpoint' if isinstance(e, requests.RequestException) else str(e)[:300])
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
