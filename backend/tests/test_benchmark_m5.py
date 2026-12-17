import pandas as pd
import pytest
from scripts.benchmark_m5 import validation_windows, weekday_mean, diagnostics


def test_windows_reserve_last_30_days():
    sales = pd.DataFrame({'sku_id': ['a']*240, 'date': pd.date_range('2015-01-01', periods=240), 'qty': 2})
    windows = list(validation_windows(sales, 3))
    assert len(windows) == 3
    assert [len(a) for _, a in windows] == [30]*3
    assert windows[-1][1].date.max() == sales.date.max()-pd.Timedelta(days=30)
    for h, a in windows:
        assert h.date.max() < a.date.min()
    for (_, a), (_, b) in zip(windows, windows[1:]):
        assert a.date.max() < b.date.min()


def test_weekday_mean_and_diagnostics():
    dates = pd.date_range('2015-01-01', periods=90)
    history = pd.DataFrame({'sku_id': 'a', 'date': dates, 'qty': dates.day_of_week+1})
    forecast = weekday_mean(history, 30)
    actual = forecast.rename(columns={'prediction': 'qty'}).copy()
    actual['qty'] = actual.date.dt.day_of_week+1
    assert diagnostics(actual, forecast)['daily_wape'] == pytest.approx(0)
    assert diagnostics(actual, forecast)['sku_30d_wape'] == pytest.approx(0)
    assert diagnostics(actual, forecast)['bias_pct'] == pytest.approx(0)
    forecast['prediction'] *= 2
    assert diagnostics(actual, forecast)['bias_pct'] == pytest.approx(100)
