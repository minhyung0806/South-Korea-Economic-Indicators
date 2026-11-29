import os,json
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from refresh import SNAP,refresh,unpack,PAIRS
st.set_page_config(page_title='Korea | Macro monitor',layout='wide')
st.title('South Korea | Economic monitor')
st.caption('Growth • external trade • monetary policy • currency competitiveness')
year=st.sidebar.slider('Display from year',2015,pd.Timestamp.now().year,2015)
@st.fragment(run_every='1h')
def dashboard():
    if st.button('Refresh official sources now') or not SNAP.exists():
        with st.spinner('Retrieving official data…'): refresh()
    x=json.loads(SNAP.read_text()); data=x['series']
    def stamp(t): return pd.Timestamp(t).tz_convert('Asia/Seoul').strftime('%Y-%m-%d %H:%M:%S KST') if t else 'Not yet successful'
    st.caption('Last complete successful refresh: '+stamp(x.get('last_success'))+' | Last attempt: '+stamp(x.get('last_attempt')))
    if x.get('errors'):
        st.warning('Some sources did not refresh. Previous successful observations are retained where available.')
        with st.expander('Refresh diagnostics'): st.json(x['errors'])
    def chart(n,title,unit,freq,transform=None,ref=None,bar=False):
        st.subheader(title)
        if n not in data: st.info('No verified API observations loaded.'); return
        d=data[n]; s=unpack(d); s=transform(s) if transform else s; s=s.dropna(); s=s[s.index.year>=year]
        if s.empty: st.info('No observations in selected period.'); return
        latest=s.index[-1]; period=str(latest.to_period('Q' if freq=='Quarterly' else 'M')) if freq!='Daily' else latest.strftime('%Y-%m-%d')
        st.metric(title,f'{s.iloc[-1]:,.2f} {unit}',label_visibility='collapsed')
        fig=go.Figure(go.Bar(x=s.index,y=s.values,marker_color=['#177c80' if v>=0 else '#c55252' for v in s]) if bar else go.Scatter(x=s.index,y=s.values,mode='lines',line=dict(color='#176b87',width=2),connectgaps=False))
        if ref is not None: fig.add_hline(y=ref,line_dash='dot',line_color='gray')
        fig.update_layout(height=250,margin=dict(l=10,r=10,t=8,b=10),yaxis_title=unit,template='plotly_white',hovermode='x unified')
        st.plotly_chart(fig,use_container_width=True,key=n)
        st.caption(f'{unit} · {freq} · Latest observation: {period} | Source: {d["source"]} | Series refresh: {stamp(d["refresh"])}')
        st.download_button('Download observations',s.rename('value').to_csv(),file_name=n+'.csv',key='csv'+n)
    a,b=st.columns(2)
    with a: chart('GDP','Real GDP growth','% YoY','Quarterly',ref=0)
    with b: chart('Trade','Merchandise trade balance','USD bn','Monthly',ref=0,bar=True)
    a,b=st.columns(2)
    with a: chart('Rate','BOK policy base rate','%','Daily')
    with b: chart('Korea CPI','Headline inflation','% YoY','Monthly',lambda s:s.asfreq('MS').pct_change(12,fill_method=None)*100,ref=2)
    st.header('Nominal exchange rates'); st.caption('KRW per one unit of foreign currency; rising values indicate won depreciation.')
    for i in range(0,4,2):
        for col,p in zip(st.columns(2),PAIRS[i:i+2]):
            with col: chart('FX '+p,'KRW per '+p,'KRW/'+p,'Daily')
    st.header('Real exchange rates'); st.caption('2015–2019 mean = 100. Higher values indicate real won depreciation versus the partner; benchmark is not absolute PPP.')
    for i in range(0,4,2):
        for col,p in zip(st.columns(2),PAIRS[i:i+2]):
            with col:
                chart('RER '+p,'Real exchange rate vs '+p,'index','Monthly',ref=100)
                if 'RER '+p in data: st.download_button('Download RER calculation inputs',pd.DataFrame(data['RER '+p]['inputs']).to_csv(index=False),file_name='RER_inputs_'+p+'.csv',key='inputs'+p)
    with st.expander('Methodology and official sources'):
        st.markdown('GDP: OECD published real year-over-year growth. Inflation: all-items CPI change from same month last year ×100. Trade: UN Comtrade merchandise exports minus imports, USD billions. FX: ECB daily reference quotes, KRW/EUR divided by foreign currency/EUR on matching dates; per one unit of currency. RER: monthly average daily cross-rate × foreign CPI / Korea CPI, divided by fixed 2015–2019 mean ×100. Only matching completed months; no interpolation. CPI baskets differ; RER is not a trade-weighted REER. Revisions can change historical values.')
        for url in ['https://data-explorer.oecd.org/','https://comtradeplus.un.org/','https://data.bis.org/topics/CBPOL','https://data.ecb.europa.eu/']: st.markdown(url)
dashboard()
