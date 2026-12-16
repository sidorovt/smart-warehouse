"""StockSight v0.1: validation, model selection, independent test and forecast."""
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from .baseline import seasonal_naive
from .features import make_sku_codes, make_training_data, make_next_features
from .metrics import score_forecast, wape
from .preprocessing import HORIZON, load_data

MAX_FORECAST_HORIZON = 90
SEED = 42
OBJECTIVES = {"lightgbm": "regression", "lightgbm_poisson": "poisson", "lightgbm_l1": "regression_l1"}
MODEL_NAMES = ("seasonal_naive", "weekday_mean_56", *OBJECTIVES)


@dataclass
class ForecastResult:
    forecast: pd.DataFrame  # sku_id, date, p10, p50, p90
    metrics: dict
    error_stats: pd.DataFrame  # sku_id, daily_error_std, test_wape


def fit_lightgbm(sales, sku_codes, objective="regression"):
    x, y = make_training_data(sales, sku_codes)
    model = LGBMRegressor(objective=objective, n_estimators=180, learning_rate=0.05, num_leaves=31,
                          min_child_samples=20, random_state=SEED, n_jobs=2,
                          deterministic=True, force_col_wise=True, verbosity=-1)
    model.fit(x, y, categorical_feature=['sku_code'])
    return model


def predict_lightgbm(model, sales, sku_codes, horizon=HORIZON):
    histories = {sku: group.sort_values('date')['qty'].astype(float).tolist()
                 for sku, group in sales.groupby('sku_id', sort=True)}
    end = sales['date'].max()
    rows = []
    for offset in range(1, horizon + 1):
        date = end + pd.Timedelta(days=offset)
        x = make_next_features(histories, sku_codes, date)
        predictions = np.maximum(0, model.predict(x))
        for sku, prediction in zip(histories, predictions):
            value = float(prediction)
            histories[sku].append(value)
            rows.append((sku, date, value))
    return pd.DataFrame(rows, columns=['sku_id', 'date', 'prediction'])


def split_history(sales):
    end = sales['date'].max()
    test_start = end - pd.Timedelta(days=HORIZON - 1)
    validation_start = test_start - pd.Timedelta(days=HORIZON)
    return (sales[sales['date'] < validation_start].copy(),
            sales[(sales['date'] >= validation_start) & (sales['date'] < test_start)].copy(),
            sales[sales['date'] >= test_start].copy())


def weekday_mean(history, horizon=HORIZON):
    recent = history.loc[history.date > history.date.max() - pd.Timedelta(days=56)].copy()
    recent['weekday'] = recent.date.dt.day_of_week
    means = recent.groupby(['sku_id', 'weekday']).qty.mean()
    dates = pd.date_range(history.date.max() + pd.Timedelta(days=1), periods=horizon)
    rows = [(sku, date, float(means.loc[(sku, date.day_of_week)]))
            for sku in sorted(history.sku_id.unique()) for date in dates]
    return pd.DataFrame(rows, columns=['sku_id', 'date', 'prediction'])


def predict_model(name, history, sku_codes, horizon=HORIZON):
    if name == 'seasonal_naive':
        return seasonal_naive(history, horizon)
    if name == 'weekday_mean_56':
        return weekday_mean(history, horizon)
    if name not in OBJECTIVES:
        raise ValueError(f'Unknown model: {name}')
    # Poisson cannot fit an entirely zero target; zero is the natural forecast.
    if not history['qty'].any():
        return seasonal_naive(history, horizon)
    return predict_lightgbm(fit_lightgbm(history, sku_codes, OBJECTIVES[name]), history, sku_codes, horizon)


def evaluate_models(history, actual, sku_codes):
    return {name: score_forecast(actual, predict_model(name, history, sku_codes))
            for name in MODEL_NAMES}


def diagnostics_from_score(score):
    daily, joined = score
    totals = joined.groupby('sku_id')[['qty', 'prediction']].sum()
    denominator = float(joined.qty.sum())
    return dict(daily_wape=daily,
                sku_30d_wape=wape(totals.qty, totals.prediction),
                bias_pct=None if denominator == 0 else float(100 * (joined.prediction.sum() - denominator) / denominator),
                actual_units=denominator)


def select_model(diagnostics):
    if all(v['sku_30d_wape'] is None for v in diagnostics.values()):
        return 'seasonal_naive'
    def key(name):
        d = diagnostics[name]
        if d['sku_30d_wape'] is None:
            return (float('inf'), float('inf'), float('inf'))
        return (d['sku_30d_wape'], abs(d['bias_pct']), d['daily_wape'])
    return min(diagnostics, key=key)


def interval_bounds(frame, stats):
    joined = frame.merge(stats[['sku_id', 'lower_error', 'upper_error']],
                         on='sku_id', validate='many_to_one')
    joined['p50'] = joined['prediction']
    joined['p10'] = np.maximum(0, joined['p50'] + np.minimum(0, joined['lower_error']))
    joined['p90'] = joined['p50'] + np.maximum(0, joined['upper_error'])
    return joined


def interval_diagnostics(frame):
    actual = frame['qty']
    below = actual < frame['p10']
    above = actual > frame['p90']
    width = frame['p90'] - frame['p10']
    score = width + 10 * np.maximum(frame['p10'] - actual, 0) + 10 * np.maximum(actual - frame['p90'], 0)
    return {'observations': len(frame), 'coverage_pct': float(100 * (~(below | above)).mean()),
            'below_pct': float(100 * below.mean()), 'above_pct': float(100 * above.mean()),
            'mean_width_units': float(width.mean()), 'mean_interval_score': float(score.mean())}


def rolling_interval_stats(train, val_errors, selected, codes):
    """Three pre-test forecast origins; retain at least 60 days of training."""
    residuals = [val_errors]
    for offset in (HORIZON, 2 * HORIZON):
        end = train.date.max() - pd.Timedelta(days=offset - HORIZON)
        start = end - pd.Timedelta(days=HORIZON - 1)
        history = train.loc[train.date < start]
        if history.date.nunique() < 60:
            continue
        actual = train.loc[train.date.between(start, end)]
        _, errors = score_forecast(actual, predict_model(selected, history, codes))
        residuals.append(errors)
    pooled = pd.concat(residuals, ignore_index=True)
    grouped = pooled.groupby('sku_id')['error']
    # Conservative empirical order statistics for each tail, without test tuning.
    def tail(values, upper):
        ordered = np.sort(values.to_numpy(dtype=float))
        n = len(ordered)
        rank = int(np.ceil((n + 1) * .9)) if upper else int(np.floor((n + 1) * .1))
        return float(ordered[max(0, min(n - 1, rank - 1))])
    bounds = grouped.agg(lower_error=lambda x: tail(x, False),
                         upper_error=lambda x: tail(x, True)).reset_index()
    return bounds, len(residuals)


def evaluate_long_horizons(sales):
    """Select at an earlier origin, before any of the 90 evaluation days."""
    end = sales.date.max()
    origin = end - pd.Timedelta(days=90)
    history = sales.loc[sales.date <= origin]
    cutoff = origin - pd.Timedelta(days=30)
    train = history.loc[history.date <= cutoff]
    validation = history.loc[history.date > cutoff]
    codes = make_sku_codes(train)
    scores = evaluate_models(train, validation, codes)
    selected = select_model({k: diagnostics_from_score(v) for k, v in scores.items()})
    actual = sales.loc[sales.date > origin]
    predictions = {name: predict_model(name, history, codes, 90)
                   for name in dict.fromkeys(('seasonal_naive', selected))}
    results = {}
    for horizon in (30, 60, 90):
        last = origin + pd.Timedelta(days=horizon)
        a = actual.loc[actual.date <= last]
        models = {}
        for name, forecast in predictions.items():
            daily, joined = score_forecast(a, forecast.loc[forecast.date <= last])
            totals = joined.groupby('sku_id')[['qty', 'prediction']].sum()
            models[name] = {'daily_wape': daily, 'sku_total_wape': wape(totals.qty, totals.prediction)}
        results[str(horizon)] = models
    return {'origin': origin.strftime('%Y-%m-%d'), 'selected_model': selected,
            'horizons': results, 'note': 'Earlier-origin exploratory evaluation; model may differ from current selection'}


def run_forecasting(sales):
    """Use validated daily sales from preprocessing.load_data()."""
    train, validation, test = split_history(sales)
    codes = make_sku_codes(train)
    val_scores = evaluate_models(train, validation, codes)
    val_diagnostics = {k: diagnostics_from_score(v) for k, v in val_scores.items()}
    selected = select_model(val_diagnostics)
    # Model selection is finished BEFORE evaluating the test period.
    train_val = pd.concat([train, validation], ignore_index=True)
    test_scores = evaluate_models(train_val, test, codes)
    _, val_errors = val_scores[selected]
    _, test_errors = test_scores[selected]

    future = predict_model(selected, sales, codes, MAX_FORECAST_HORIZON)

    # Empirical residual quantiles from validation, not from test.
    grouped = val_errors.groupby('sku_id')['error']
    stats = grouped.agg(daily_error_std='std').reset_index()
    stats['daily_error_std'] = stats['daily_error_std'].fillna(0.0)
    stats['lower_error'] = stats['sku_id'].map(grouped.quantile(0.1))
    stats['upper_error'] = stats['sku_id'].map(grouped.quantile(0.9))
    sku_wape = {sku: wape(g['qty'], g['prediction']) for sku, g in test_errors.groupby('sku_id')}
    stats['test_wape'] = stats['sku_id'].map(sku_wape)
    # Apply exactly the same interval construction to held-out test predictions.
    test_intervals = interval_bounds(test_errors, stats)
    interval_test_baseline = interval_diagnostics(test_intervals)
    bounds, calibration_windows = rolling_interval_stats(train, val_errors, selected, codes)
    interval_test = interval_diagnostics(interval_bounds(test_errors, bounds))
    future = interval_bounds(future, bounds)
    forecast = future[['sku_id', 'date', 'p10', 'p50', 'p90']].sort_values(['sku_id', 'date']).reset_index(drop=True)

    test_base = test_scores['seasonal_naive'][0]
    test_selected = test_scores[selected][0]
    improvement = None if test_base is None or test_base == 0 or test_selected is None else float(100 * (test_base - test_selected) / test_base)
    metrics = {
        'selected_model': selected,
        'selection_metric': 'sku_30d_wape; ties: absolute bias, daily WAPE',
        'validation_diagnostics': val_diagnostics,
        'test_diagnostics': {k: diagnostics_from_score(v) for k, v in test_scores.items()},
        'validation_wape': {k: v[0] for k, v in val_scores.items()},
        'test_wape': {k: v[0] for k, v in test_scores.items()},
        'selected_test_wape': test_selected,
        'relative_improvement_vs_baseline_pct': improvement,
        'horizon_days': MAX_FORECAST_HORIZON,
        'evaluation_horizon_days': HORIZON,
        'long_horizon_backtest': evaluate_long_horizons(sales),
        'train_end': train['date'].max().strftime('%Y-%m-%d'),
        'validation_end': validation['date'].max().strftime('%Y-%m-%d'),
        'test_end': test['date'].max().strftime('%Y-%m-%d'),
        'forecast_start': forecast['date'].min().strftime('%Y-%m-%d'),
        'forecast_end': forecast['date'].max().strftime('%Y-%m-%d'),
        'interval_test': interval_test,
        'interval_test_baseline': interval_test_baseline,
        'interval_calibration_windows': calibration_windows,
        'interval_method': 'per-SKU rolling-origin empirical residual order statistics; approximate, no coverage guarantee',
    }
    return ForecastResult(forecast, metrics, stats[['sku_id', 'daily_error_std', 'test_wape']])


def main():
    root = Path(__file__).resolve().parents[3]
    sales, _ = load_data(root / 'data/sales.csv', root / 'data/stock.csv')
    result = run_forecasting(sales)
    output = root / 'data' / 'output'
    output.mkdir(parents=True, exist_ok=True)
    result.forecast.to_csv(output / 'forecast.csv', index=False, date_format='%Y-%m-%d', encoding='utf-8-sig')
    result.error_stats.to_csv(output / 'error_stats.csv', index=False, encoding='utf-8-sig')
    (output / 'metrics.json').write_text(json.dumps(result.metrics, indent=2, allow_nan=False), encoding='utf-8')
    print('StockSight: forecasting complete')
    print(json.dumps(result.metrics, indent=2, allow_nan=False))
    print(f'Forecast rows: {len(result.forecast)}')
    print(result.forecast.head().round(2).to_string(index=False))
    print(f'Output: {output}')


if __name__ == '__main__':
    main()
