import pandas as pd
import pytest

from backend.app.services.inventory import calculate_replenishment, build_recommendations


def calc(**kwargs):
    params = dict(demand=[20] * 30, stock_on_hand=80, on_order=0, lead_time_days=5,
                  moq=20, order_multiple=10, daily_error_std=6)
    params.update(kwargs)
    return calculate_replenishment(**params)


def test_reference_calculation():
    r = calc()
    assert r['safety_stock'] == 35
    assert r['reorder_point'] == 135
    assert r['forecast_coverage'] == 240
    assert r['recommended_qty'] == 200
    assert r['stockout_day'] == 4
    assert r['status'] == 'stockout_risk'


def test_minimum_and_multiple():
    assert calc(stock_on_hand=274, moq=25)['recommended_qty'] == 30


def test_no_order_despite_moq():
    assert calc(stock_on_hand=275, moq=100)['recommended_qty'] == 0


def test_on_order_reduces_q_not_risk():
    r = calc(on_order=200)
    assert r['recommended_qty'] == 0
    assert r['stockout_risk'] is True


def test_nonconstant_forecast():
    r = calc(demand=list(range(1, 31)), daily_error_std=0, stock_on_hand=40)
    assert r['forecast_lead_time'] == 15
    assert r['forecast_coverage'] == 78
    assert r['recommended_qty'] == 40
    assert r['status'] == 'replenish'


def test_excess_and_zero_demand():
    assert calc(stock_on_hand=1000)['excess_stock'] is True
    r = calc(demand=[0] * 30, daily_error_std=0, stock_on_hand=0)
    assert r['recommended_qty'] == 0
    assert r['stockout_day'] is None
    assert r['status'] == 'normal'


@pytest.mark.parametrize('bad', [{'lead_time_days':24}, {'order_multiple':0}, {'daily_error_std':float('nan')}, {'demand':[-1]*30}])
def test_invalid_inputs(bad):
    with pytest.raises(ValueError):
        calc(**bad)


def test_integration_and_stale_dates():
    stock = pd.DataFrame([dict(sku_id='A', name='Test', category='Test', supplier_id='S', stock_on_hand=80,
                               on_order=0, lead_time_days=5, moq=20, order_multiple=10, purchase_cost=2,
                               as_of_date='2026-12-02')])
    forecast = pd.DataFrame(dict(sku_id=['A']*30, date=pd.date_range('2026-12-03', periods=30), p50=[20]*30))
    errors = pd.DataFrame(dict(sku_id=['A'], daily_error_std=[6]))
    result = build_recommendations(stock, forecast, errors)
    assert result.loc[0, 'recommended_qty'] == 200
    assert result.loc[0, 'order_cost'] == 400
    forecast['date'] += pd.Timedelta(days=1)
    with pytest.raises(ValueError, match='forecast dates'):
        build_recommendations(stock, forecast, errors)
