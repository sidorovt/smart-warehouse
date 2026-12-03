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

SEED = 42


@dataclass
class ForecastResult:
    forecast: pd.DataFrame  # sku_id, date, p10, p50, p90
    metrics: dict
    error_stats: pd.DataFrame  # sku_id, daily_error_std, test_wape


def fit_lightgbm(sales, sku_codes):
    x, y = make_training_data(sales, sku_codes)
    model = LGBMRegressor(n_estimators=180, learning_rate=0.05, num_leaves=31,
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


def evaluate_models(history, actual, sku_codes):
    baseline = seasonal_naive(history, HORIZON)
    ml = predict_lightgbm(fit_lightgbm(history, sku_codes), history, sku_codes)
    return {'seasonal_naive': score_forecast(actual, baseline),
            'lightgbm': score_forecast(actual, ml)}


def run_forecasting(sales):
    """Use validated daily sales from preprocessing.load_data()."""
    train, validation, test = split_history(sales)
    codes = make_sku_codes(train)
    val_scores = evaluate_models(train, validation, codes)
    b, m = (val_scores[name][0] for name in ('seasonal_naive', 'lightgbm'))
    selected = 'lightgbm' if m is not None and (b is None or m < b) else 'seasonal_naive'
    # Model selection is finished BEFORE evaluating the test period.
    train_val = pd.concat([train, validation], ignore_index=True)
    test_scores = evaluate_models(train_val, test, codes)
    _, val_errors = val_scores[selected]
    _, test_errors = test_scores[selected]

    if selected == 'lightgbm':
        future = predict_lightgbm(fit_lightgbm(sales, codes), sales, codes)
    else:
        future = seasonal_naive(sales, HORIZON)

    # Empirical residual quantiles from validation, not from test.
    grouped = val_errors.groupby('sku_id')['error']
    stats = grouped.agg(daily_error_std='std').reset_index()
    stats['daily_error_std'] = stats['daily_error_std'].fillna(0.0)
    stats['lower_error'] = stats['sku_id'].map(grouped.quantile(0.1))
    stats['upper_error'] = stats['sku_id'].map(grouped.quantile(0.9))
    sku_wape = {sku: wape(g['qty'], g['prediction']) for sku, g in test_errors.groupby('sku_id')}
    stats['test_wape'] = stats['sku_id'].map(sku_wape)
    future = future.merge(stats, on='sku_id', validate='many_to_one')
    future['p50'] = future['prediction']  # point prediction, not fitted median quantile
    future['p10'] = np.maximum(0, future['p50'] + np.minimum(0, future['lower_error']))
    future['p90'] = future['p50'] + np.maximum(0, future['upper_error'])
    forecast = future[['sku_id', 'date', 'p10', 'p50', 'p90']].sort_values(['sku_id', 'date']).reset_index(drop=True)

    test_base = test_scores['seasonal_naive'][0]
    test_selected = test_scores[selected][0]
    improvement = None if test_base is None or test_base == 0 or test_selected is None else float(100 * (test_base - test_selected) / test_base)
    metrics = {
        'selected_model': selected,
        'validation_wape': {k: v[0] for k, v in val_scores.items()},
        'test_wape': {k: v[0] for k, v in test_scores.items()},
        'selected_test_wape': test_selected,
        'relative_improvement_vs_baseline_pct': improvement,
        'horizon_days': HORIZON,
        'train_end': train['date'].max().strftime('%Y-%m-%d'),
        'validation_end': validation['date'].max().strftime('%Y-%m-%d'),
        'test_end': test['date'].max().strftime('%Y-%m-%d'),
        'forecast_start': forecast['date'].min().strftime('%Y-%m-%d'),
        'forecast_end': forecast['date'].max().strftime('%Y-%m-%d'),
        'interval_method': 'approximate empirical validation residual quantiles; not calibrated',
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
