"""Offline rolling-origin comparison; never scores the last 30 observed days."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.app.ml.features import make_sku_codes
from backend.app.ml.forecasting import MODEL_NAMES, predict_model, weekday_mean, diagnostics_from_score
from backend.app.ml.metrics import score_forecast
from backend.app.ml.preprocessing import HORIZON, load_data

ROOT = Path(__file__).resolve().parents[1]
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


def diagnostics(actual, forecast):
    result = diagnostics_from_score(score_forecast(actual, forecast))
    if result['actual_units'] <= 0:
        raise ValueError('WAPE undefined: zero total observed demand')
    return result


def benchmark(sales, folds=3):
    results = []
    for history, actual in validation_windows(sales, folds):
        start, end = actual.date.min(), actual.date.max()
        print(f"Validation {start.date()} .. {end.date()}", flush=True)
        codes = make_sku_codes(history)
        predictions = {}
        for name in MODEL_NAMES:
            print(f"  forecasting {name}", flush=True)
            predictions[name] = predict_model(name, history, codes)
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
