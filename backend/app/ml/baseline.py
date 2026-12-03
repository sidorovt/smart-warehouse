"""Weekly seasonal naive baseline."""
import pandas as pd


def seasonal_naive(sales, horizon=30):
    rows = []
    for sku, group in sales.groupby('sku_id', sort=True):
        group = group.sort_values('date')
        if len(group) < 7:
            raise ValueError(f'{sku}: seasonal naive requires at least 7 days')
        last_week = group['qty'].tail(7).tolist()
        end = group['date'].iloc[-1]
        for i in range(horizon):
            rows.append((sku, end + pd.Timedelta(days=i + 1), float(last_week[i % 7])))
    return pd.DataFrame(rows, columns=['sku_id', 'date', 'prediction'])
