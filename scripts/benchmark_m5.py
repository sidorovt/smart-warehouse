"""Offline rolling-origin comparison; never scores the last 30 observed days."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from backend.app.ml.baseline import seasonal_naive
from backend.app.ml.features import make_sku_codes, make_training_data
from backend.app.ml.forecasting import predict_lightgbm
from backend.app.ml.metrics import score_forecast
from backend.app.ml.preprocessing import HORIZON, load_data

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
OBJECTIVES = {"lightgbm": "regression", "lightgbm_poisson": "poisson", "lightgbm_l1": "regression_l1"}


def validation_windows(sales, folds=3):
    if folds < 1:
        raise ValueError("folds must be positive")
    last = sales.date.max() - pd.Timedelta(days=HORIZON)
    for i in range(folds - 1, -1, -1):
        end = last - pd.Timedelta(days=i * HORIZON)
        start = end - pd.Timedelta(days=HORIZON - 1)
        history = sales.loc[sales.date < start].copy()
        actual = sales.loc[sales.date.between(start, end)].copy()
        if history.empty or history.groupby('sku_id').size().min() < 56:
            raise ValueError("insufficient history for requested folds")
        if len(actual) != HORIZON * sales.sku_id.nunique():
            raise ValueError("incomplete validation window")
        if set(history.sku_id) != set(actual.sku_id):
            raise ValueError("SKU mismatch across window")
        yield history, actual


def weekday_mean(history, horizon=HORIZON):
    recent = history.loc[history.date > history.date.max() - pd.Timedelta(days=56)].copy()
    recent['weekday'] = recent.date.dt.dayofweek
    means = recent.groupby(['sku_id', 'weekday']).qty.mean()
    dates = pd.date_range(history.date.max() + pd.Timedelta(days=1), periods=horizon)
    rows = [(sku, date, float(means.loc[(sku, date.dayofweek)]))
            for sku in sorted(history.sku_id.unique()) for date in dates]
    return pd.DataFrame(rows, columns=['sku_id', 'date', 'prediction'])


def diagnostics(actual, forecast):
    daily, joined = score_forecast(actual, forecast)
    totals = joined.groupby('sku_id')[['qty', 'prediction']].sum()
    denominator = float(joined.qty.sum())
    if denominator <= 0:
        raise ValueError("WAPE undefined: zero total observed demand")
    return dict(daily_wape=daily,
                sku_30d_wape=float(100 * (totals.qty - totals.prediction).abs().sum() / denominator),
                bias_pct=float(100 * (joined.prediction.sum() - denominator) / denominator),
                actual_units=denominator)


def benchmark(sales, folds=3):
    results = []
    for history, actual in validation_windows(sales, folds):
        start, end = actual.date.min(), actual.date.max()
        print(f"Validation {start.date()} .. {end.date()}", flush=True)
        codes = make_sku_codes(history)
        x, y = make_training_data(history, codes)
        predictions = {"seasonal_naive": seasonal_naive(history),
                       "weekday_mean_56": weekday_mean(history)}
        for name, objective in OBJECTIVES.items():
            print(f"  fitting {name}", flush=True)
            model = LGBMRegressor(objective=objective, n_estimators=180,
                                  learning_rate=0.05, num_leaves=31,
                                  min_child_samples=20, random_state=SEED,
                                  n_jobs=2, deterministic=True, force_col_wise=True, verbosity=-1)
            model.fit(x, y, categorical_feature=['sku_code'])
            predictions[name] = predict_lightgbm(model, history, codes)
        scores = {name: diagnostics(actual, forecast) for name, forecast in predictions.items()}
        results.append(dict(train_end=str(history.date.max().date()), validation_start=str(start.date()),
                            validation_end=str(end.date()), scores=scores))
    aggregate = {}
    for name in results[0]['scores']:
        records = [r['scores'][name] for r in results]
        weight = sum(r['actual_units'] for r in records)
        aggregate[name] = {metric: float(sum(r[metric]*r['actual_units'] for r in records) / weight)
                           for metric in ('daily_wape', 'sku_30d_wape', 'bias_pct')}
    base = aggregate['seasonal_naive']['daily_wape']
    for scores in aggregate.values():
        scores['relative_improvement_vs_baseline_pct'] = None if base == 0 else 100 * (base - scores['daily_wape']) / base
    ranking = sorted(aggregate, key=lambda n: aggregate[n]['daily_wape'])
    return dict(method='expanding-window, non-overlapping 30-day validation periods',
                reserved_last_30_days_not_scored=True,
                reserved_start=str((sales.date.max()-pd.Timedelta(days=HORIZON-1)).date()),
                reserved_end=str(sales.date.max().date()),
                folds=results, aggregate=aggregate, ranking_by_daily_wape=ranking,
                note='Exploratory comparison. Original final period was already evaluated in v0.2 initial experiment. No fresh independent test claim.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sales', type=Path, default=ROOT/'data/m5/processed/sales.csv')
    parser.add_argument('--stock', type=Path, default=ROOT/'data/m5/processed/stock.csv')
    parser.add_argument('--folds', type=int, default=3)
    parser.add_argument('--output', type=Path, default=ROOT/'data/m5/processed/benchmark.json')
    args = parser.parse_args()
    sales, _ = load_data(args.sales, args.stock)
    report = benchmark(sales, args.folds)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(report['aggregate'], indent=2, allow_nan=False))
    print(f"Ranking: {report['ranking_by_daily_wape']}\nOutput: {args.output}")


if __name__ == '__main__':
    main()
