import pandas as pd
import pytest
from backend.app.ml.preprocessing import validate_data

@pytest.fixture
def data():
    dates = pd.date_range('2025-01-01', periods=200)
    sales = pd.DataFrame(dict(sku_id='A', date=dates.strftime('%Y-%m-%d'), qty=10, price=5, warehouse='W'))
    stock = pd.DataFrame([dict(sku_id='A', name='A', category='C', supplier_id='S', stock_on_hand=0,
        on_order=0, lead_time_days=7, moq=1, order_multiple=1, purchase_cost=3, as_of_date=dates[-1].strftime('%Y-%m-%d'))])
    return sales, stock

def test_clean(data):
    s,t,r = validate_data(*data, repair=True, return_report=True)
    assert len(s)==200 and r['added_dates']==0 and r['snapshot_zero_stock_skus']==1
    assert r['historical_stockout_status']=='unknown_no_daily_stock_history'

def test_repair(data):
    s,t=data
    s=s.drop(index=10)
    s.loc[20,'qty']=None
    s.loc[30,'price']=None
    s.loc[40,'qty']=100
    s.loc[50,'qty']=0
    s,t,r=validate_data(s,t,repair=True,return_report=True)
    assert len(s)==200 and r['added_dates']==1 and r['imputed_qty']==2 and r['imputed_price']==2
    assert s.loc[10,'qty']==10 and s.loc[40,'qty']==100 and s.loc[50,'qty']==0
    assert r['outliers_iqr']==2 and r['zero_sales_days']==1
    assert len(r['repairs'][0]['affected_dates'])==3

@pytest.mark.parametrize('kind',['long_gap','edge','negative','invalid','duplicate','stock_missing','too_many'])
def test_reject(data,kind):
    s,t=data
    if kind=='long_gap': s=s.drop(index=range(10,14))
    elif kind=='edge': s.loc[0,'qty']=None
    elif kind=='negative': s.loc[10,'qty']=-1
    elif kind=='invalid': s['qty']=s['qty'].astype(object); s.loc[10,'qty']='bad'
    elif kind=='duplicate': s=pd.concat([s,s.iloc[[10]]])
    elif kind=='stock_missing': t.loc[0,'stock_on_hand']=None
    elif kind=='too_many': s.loc[list(range(10,50,3)),'qty']=None
    with pytest.raises(ValueError): validate_data(s,t,repair=True,return_report=True)

def test_strict_default(data):
    s,t=data
    with pytest.raises(ValueError): validate_data(s.drop(index=10),t)
