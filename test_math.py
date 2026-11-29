import pandas as pd
from refresh import rer
m=pd.date_range('2015-01-01','2020-01-01',freq='MS'); fx=pd.Series(100.,index=m); kr=pd.Series(100.,index=m); other=pd.Series(100.,index=m); fx.iloc[-1]=120
r,q=rer(fx,kr,other)
assert abs(r.loc['2015':'2019'].mean()-100)<1e-10
assert abs(r.iloc[-1]-120)<1e-10
r2,_=rer(fx,kr,other*3)
assert (abs(r-r2)<1e-10).all()
print('PASS: benchmark, depreciation direction, CPI scaling invariance')
from public_sources import cross_rate
k=pd.Series([1600.,1500.],index=pd.to_datetime(['2025-01-01','2025-01-02']))
u=pd.Series([1.15,1.2],index=k.index)
assert abs(cross_rate(k,u).iloc[0]-1600/1.15)<1e-10
assert len(cross_rate(k,u.iloc[1:]))==1
print('PASS: cross-rate arithmetic and same-date matching')
