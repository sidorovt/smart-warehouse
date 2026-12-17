import numpy as np
import pandas as pd
import pytest

from backend.app.ml.baseline import seasonal_naive
from backend.app.ml.features import make_training_data, make_sku_codes, make_next_features
from backend.app.ml.forecasting import run_forecasting, split_history, MODEL_NAMES, select_model, interval_bounds, interval_diagnostics
from backend.app.ml.metrics import wape, score_forecast


def sample_sales():
    dates = pd.date_range('2025-12-03', periods=365)
    rng = np.random.default_rng(42)
    return pd.DataFrame([(f'SKU-{sku:03d}', date, int(rng.poisson(12 + sku + 5 * (date.day_of_week >= 5))))
                         for sku in range(1, 4) for date in dates], columns=['sku_id', 'date', 'qty'])


def test_wape():
    assert wape([10, 20], [8, 24]) == pytest.approx(20)
    assert wape([0, 0], [1, 1]) is None


def test_baseline():
    sales = pd.DataFrame({'sku_id': ['a'] * 7, 'date': pd.date_range('2026-01-01', periods=7), 'qty': range(1, 8)})
    prediction = seasonal_naive(sales, 10)
    assert prediction['prediction'].tolist() == [1, 2, 3, 4, 5, 6, 7, 1, 2, 3]
    assert prediction['date'].min() == pd.Timestamp('2026-01-08')


def test_features_use_only_past():
    sales = pd.DataFrame({'sku_id': ['a'] * 40, 'date': pd.date_range('2026-01-01', periods=40), 'qty': range(40)})
    codes = make_sku_codes(sales)
    x, y = make_training_data(sales, codes)
    assert y.iloc[0] == 28
    assert x.iloc[0]['lag_1'] == 27
    assert x.iloc[0]['rolling_mean_7'] == 24
    assert x.iloc[0]['rolling_mean_28'] == 13.5
    online = make_next_features({'a': list(range(28))}, codes, sales['date'].iloc[28])
    np.testing.assert_allclose(x.iloc[0].to_numpy(), online.iloc[0].to_numpy())


def test_split():
    train, val, test = split_history(sample_sales())
    assert [len(x) for x in (train, val, test)] == [915, 90, 90]
    assert train['date'].max() < val['date'].min() < test['date'].min()


def test_missing_forecast_dates():
    sales = sample_sales().iloc[:1]
    with pytest.raises(ValueError):
        score_forecast(sales, seasonal_naive(sample_sales(), 1))


def test_end_to_end():
    sales = sample_sales()
    result = run_forecasting(sales)
    f = result.forecast
    assert len(f) == 270
    assert f.groupby('sku_id').size().eq(90).all()
    assert set(result.metrics['long_horizon_backtest']['horizons']) == {'30', '60', '90'}
    assert not f.duplicated(['sku_id', 'date']).any()
    assert f['date'].min() == sales['date'].max() + pd.Timedelta(days=1)
    assert np.isfinite(f[['p10', 'p50', 'p90']]).all().all()
    assert ((0 <= f['p10']) & (f['p10'] <= f['p50']) & (f['p50'] <= f['p90'])).all()
    assert set(result.metrics['test_wape']) == set(MODEL_NAMES)
    assert len(result.error_stats) == 3
    assert result.metrics['interval_test']['observations'] == 90
    assert result.metrics['interval_test_baseline']['observations'] == 90
    assert result.metrics['interval_calibration_windows'] == 3
    assert 0 <= result.metrics['interval_test']['coverage_pct'] <= 100


def test_selection_uses_monthly_error_then_bias():
    scores = {'a': dict(sku_30d_wape=20, bias_pct=10, daily_wape=30),
              'b': dict(sku_30d_wape=15, bias_pct=-5, daily_wape=50),
              'c': dict(sku_30d_wape=15, bias_pct=2, daily_wape=60)}
    assert select_model(scores) == 'c'
    assert select_model({'seasonal_naive': dict(sku_30d_wape=None)}) == 'seasonal_naive'


def test_interval_diagnostics():
    frame = pd.DataFrame({'sku_id': ['a'] * 4, 'prediction': [2., 2., 2., 2.],
                          'qty': [0., 1., 3., 5.]})
    stats = pd.DataFrame({'sku_id': ['a'], 'lower_error': [-1.], 'upper_error': [1.]})
    result = interval_diagnostics(interval_bounds(frame, stats))
    assert result['coverage_pct'] == 50
    assert result['below_pct'] == 25
    assert result['above_pct'] == 25
    assert result['mean_width_units'] == 2
    assert result['mean_interval_score'] == 9.5
