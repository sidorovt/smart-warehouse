"""Forecast metrics and date-aligned residuals."""
import numpy as np


def wape(actual, predicted):
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if actual.shape != predicted.shape or not actual.size:
        raise ValueError('WAPE requires non-empty arrays of identical shape')
    denominator = np.abs(actual).sum()
    if denominator == 0:
        return None
    return float(100 * np.abs(actual - predicted).sum() / denominator)


def score_forecast(actual, forecast):
    joined = actual[['sku_id', 'date', 'qty']].merge(
        forecast, on=['sku_id', 'date'], how='outer', validate='one_to_one', indicator=True)
    if not joined['_merge'].eq('both').all():
        raise ValueError('Forecast and actual dates/SKUs do not match')
    joined = joined.drop(columns='_merge')
    if not np.isfinite(joined[['qty', 'prediction']].to_numpy(dtype=float)).all():
        raise ValueError('Non-finite forecast or actual')
    joined['error'] = joined['qty'] - joined['prediction']
    return wape(joined['qty'], joined['prediction']), joined
