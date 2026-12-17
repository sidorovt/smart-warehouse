"""Past-only features for daily demand forecasting."""
import numpy as np
import pandas as pd

LAGS = (1, 7, 14, 28)
WINDOWS = (7, 28)
FEATURES = ['sku_code', 'day_of_week', 'month', *[f'lag_{n}' for n in LAGS], *[f'rolling_mean_{n}' for n in WINDOWS]]


def make_sku_codes(sales):
    return {sku: i for i, sku in enumerate(sorted(sales['sku_id'].unique()))}


def make_training_data(sales, sku_codes):
    frame = sales[['sku_id', 'date', 'qty']].sort_values(['sku_id', 'date']).copy()
    frame['sku_code'] = frame['sku_id'].map(sku_codes).astype(int)
    frame['day_of_week'] = frame['date'].dt.day_of_week
    frame['month'] = frame['date'].dt.month
    groups = frame.groupby('sku_id')['qty']
    for n in LAGS:
        frame[f'lag_{n}'] = groups.shift(n)
    for n in WINDOWS:
        frame[f'rolling_mean_{n}'] = groups.transform(lambda s: s.shift(1).rolling(n).mean())
    frame = frame.dropna(subset=FEATURES)
    return frame[FEATURES], frame['qty']


def make_next_features(histories, sku_codes, date):
    rows = []
    for sku, values in histories.items():
        rows.append([sku_codes[sku], date.day_of_week, date.month,
                     *[values[-n] for n in LAGS],
                     *[np.mean(values[-n:]) for n in WINDOWS]])
    result = pd.DataFrame(rows, columns=FEATURES)
    result['sku_code'] = result['sku_code'].astype(int)
    return result
