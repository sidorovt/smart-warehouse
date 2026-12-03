"""Prepare real M5 sales/prices and synthetic stock for StockSight v0.1 schema."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.app.ml.preprocessing import HORIZON, MIN_HISTORY, REVIEW_DAYS, build_eda, load_data, validate_data

ROOT = Path(__file__).resolve().parents[1]
META = ['item_id', 'cat_id', 'dept_id', 'store_id']


def prepare(raw_dir: Path, output_dir: Path, store='CA_1', sku_count=500, days=730, seed=42):
    if days < MIN_HISTORY or sku_count < 1:
        raise ValueError(f'Need at least {MIN_HISTORY} days and one SKU')
    raw_dir, output_dir = Path(raw_dir), Path(output_dir)
    if output_dir.resolve() in (raw_dir.resolve(), (ROOT / 'data').resolve()):
        raise ValueError('Output must not overwrite raw or built-in demo files')
    sales_path = raw_dir / 'sales_train_evaluation.csv'
    for path in (sales_path, raw_dir / 'calendar.csv', raw_dir / 'sell_prices.csv'):
        if not path.is_file():
            raise FileNotFoundError(path)
    header = pd.read_csv(sales_path, nrows=0).columns
    day_cols = sorted((c for c in header if c.startswith('d_') and c[2:].isdigit()), key=lambda c: int(c[2:]))
    if len(day_cols) < days:
        raise ValueError(f'Only {len(day_cols)} historical days available')
    day_cols = day_cols[-days:]
    calendar = pd.read_csv(raw_dir / 'calendar.csv', usecols=['d', 'date', 'wm_yr_wk'])
    calendar = calendar[calendar['d'].isin(day_cols)].copy()
    calendar['date'] = pd.to_datetime(calendar['date'], format='%Y-%m-%d', errors='raise')
    calendar = calendar.sort_values('date')
    if (len(calendar) != days or calendar['d'].tolist() != day_cols
            or calendar['wm_yr_wk'].isna().any()
            or not calendar['date'].diff().dropna().eq(pd.Timedelta(days=1)).all()):
        raise ValueError('Missing, duplicate or unordered calendar days')
    weeks = set(calendar['wm_yr_wk'])
    print(f'Calendar: {calendar.date.min():%Y-%m-%d} .. {calendar.date.max():%Y-%m-%d}', flush=True)
    # Read in chunks to avoid holding all 30,490 series in RAM.
    parts = []
    for chunk in pd.read_csv(sales_path, usecols=META + day_cols, chunksize=1024,
                             dtype={**{c: str for c in META}, **{c: 'int32' for c in day_cols}}):
        subset = chunk.loc[chunk.store_id.eq(store)]
        if not subset.empty:
            parts.append(subset)
    if not parts:
        raise ValueError(f'Store not found: {store}')
    wide = pd.concat(parts, ignore_index=True)
    if wide[META].isna().any().any() or wide.item_id.duplicated().any() or (wide[day_cols] < 0).any().any():
        raise ValueError('Invalid M5 item metadata, duplicate items or negative sales')
    train_cols = day_cols[:-2 * HORIZON]
    active = wide.loc[wide[train_cols].sum(axis=1).gt(0)].copy()
    print(f'{store}: {len(wide)} series, {len(active)} with positive training sales', flush=True)
    # Only relevant prices. No imputed prices, no filtering by forecast accuracy.
    prices_parts = []
    for chunk in pd.read_csv(raw_dir / 'sell_prices.csv', usecols=['store_id', 'item_id', 'wm_yr_wk', 'sell_price'], chunksize=200_000):
        subset = chunk.loc[chunk.store_id.eq(store) & chunk.item_id.isin(active.item_id) & chunk.wm_yr_wk.isin(weeks)]
        if not subset.empty:
            prices_parts.append(subset)
    if not prices_parts:
        raise ValueError('No matching price data')
    prices = pd.concat(prices_parts, ignore_index=True)
    if prices.duplicated(['store_id', 'item_id', 'wm_yr_wk']).any():
        raise ValueError('Duplicate weekly prices')
    prices = prices.loc[np.isfinite(prices.sell_price) & prices.sell_price.gt(0)]
    complete = prices.groupby('item_id').wm_yr_wk.nunique()
    eligible = active.loc[active.item_id.isin(complete[complete.eq(len(weeks))].index)].sort_values('item_id')
    print(f'Eligible with complete weekly prices: {len(eligible)}', flush=True)
    if len(eligible) < sku_count:
        raise ValueError(f'Only {len(eligible)} eligible SKU; requested {sku_count}. Use --sku-count {len(eligible)} or another store.')
    rng = np.random.default_rng(seed)
    chosen = eligible.iloc[np.sort(rng.choice(len(eligible), size=sku_count, replace=False))].copy()
    sales = chosen.melt(id_vars=['item_id', 'store_id'], value_vars=day_cols, var_name='d', value_name='qty')
    sales = sales.merge(calendar, on='d', validate='many_to_one')
    sales = sales.merge(prices, on=['store_id', 'item_id', 'wm_yr_wk'], how='left', validate='many_to_one')
    if sales.sell_price.isna().any():
        raise ValueError('Missing selected daily price')
    sales = sales.rename(columns={'item_id': 'sku_id', 'store_id': 'warehouse', 'sell_price': 'price'})
    sales = sales[['sku_id', 'date', 'qty', 'price', 'warehouse']].sort_values(['sku_id', 'date']).reset_index(drop=True)
    # Synthetic snapshot only; no actual stock, supplier or purchase price in M5.
    end = sales.date.max()
    recent = sales.loc[sales.date.gt(end - pd.Timedelta(days=28))].groupby('sku_id').qty.mean()
    latest = sales.loc[sales.date.eq(end)].set_index('sku_id').price
    stock_rows = []
    for item in chosen.itertuples(index=False):
        avg = float(recent[item.item_id])
        lead = int(rng.integers(3, 22))  # <= 23 for current 30-day horizon and 7-day review
        multiple = int(rng.choice([1, 2, 5, 6, 10, 12]))
        coverage = float(rng.choice([rng.uniform(1, 5), rng.uniform(8, 20), rng.uniform(30, 55)]))
        stock_rows.append(dict(sku_id=item.item_id, name=item.item_id, category=item.cat_id,
            supplier_id='SYN-' + item.dept_id, stock_on_hand=int(np.ceil(avg * coverage)),
            on_order=int(np.ceil(avg * rng.choice([0, 0, 3, 7]))), lead_time_days=lead,
            moq=multiple * int(rng.integers(1, 4)), order_multiple=multiple,
            purchase_cost=round(float(latest[item.item_id]) * float(rng.uniform(.55, .8)), 2),
            as_of_date=end))
    stock = pd.DataFrame(stock_rows)
    # Match the existing validator's CSV date contract.
    sales['date'] = sales.date.dt.strftime('%Y-%m-%d')
    stock['as_of_date'] = stock.as_of_date.dt.strftime('%Y-%m-%d')
    sales, stock = validate_data(sales, stock)
    assert len(sales) == sku_count * days and len(stock) == sku_count
    eda = build_eda(sales, stock)
    output_dir.mkdir(parents=True, exist_ok=True)
    sales.to_csv(output_dir / 'sales.csv', index=False, date_format='%Y-%m-%d', encoding='utf-8-sig')
    stock.to_csv(output_dir / 'stock.csv', index=False, date_format='%Y-%m-%d', encoding='utf-8-sig')
    eda.to_csv(output_dir / 'eda_by_sku.csv', index=False, encoding='utf-8-sig')
    # Re-read generated CSVs through the exact import path.
    load_data(output_dir / 'sales.csv', output_dir / 'stock.csv')
    report = dict(source='M5 Forecasting - Accuracy', store=store, seed=seed, currency='USD',
        stock_parameters='synthetic; not actual Walmart inventory or costs',
        selection='seeded sample of SKU with positive training sales and complete prices across the retrospective window',
        store_series=len(wide), active_training_series=len(active), eligible_series=len(eligible),
        sku_count=len(stock), history_days=days, sales_rows=len(sales),
        period_start=sales.date.min().strftime('%Y-%m-%d'), period_end=end.strftime('%Y-%m-%d'),
        train_end=calendar.iloc[-2 * HORIZON - 1].date.strftime('%Y-%m-%d'),
        total_units=int(sales.qty.sum()), zero_sale_rows=int(sales.qty.eq(0).sum()),
        zero_sale_pct=round(float(sales.qty.eq(0).mean()*100), 2),
        potential_iqr_outliers=int(eda.outliers_iqr.sum()),
        categories={str(k): int(v) for k,v in stock.category.value_counts().items()},
        min_price=float(sales.price.min()), max_price=float(sales.price.max()),
        sales_file_bytes=(output_dir / 'sales.csv').stat().st_size,
        stock_file_bytes=(output_dir / 'stock.csv').stat().st_size,
        current_upload_limit_bytes=20 * 1024 * 1024)
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    print(f'Validation OK. Output: {output_dir}', flush=True)
    if report['sales_file_bytes'] > report['current_upload_limit_bytes']:
        print('NOTE: sales.csv exceeds 20 MiB upload limit; do not upload until API/proxy are adapted.', flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=ROOT / 'data/m5/raw')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data/m5/processed')
    parser.add_argument('--store', default='CA_1')
    parser.add_argument('--sku-count', type=int, default=500)
    parser.add_argument('--days', type=int, default=730)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    prepare(args.raw_dir, args.output_dir, args.store, args.sku_count, args.days, args.seed)


if __name__ == '__main__':
    main()
