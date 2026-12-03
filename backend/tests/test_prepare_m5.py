"""Small synthetic fixtures verify ETL contracts, not actual M5 model quality."""
import numpy as np
import pandas as pd
import pytest
from scripts.prepare_m5 import prepare
from backend.app.ml.preprocessing import load_data


def fixture(raw, n=8, days=730):
    raw.mkdir()
    labels = [f'd_{i+1}' for i in range(days)]
    dates = pd.date_range('2014-05-24', periods=days)
    weeks = np.arange(days) // 7 + 10000
    pd.DataFrame({'d': labels, 'date': dates, 'wm_yr_wk': weeks}).to_csv(raw/'calendar.csv', index=False)
    rows, prices = [], []
    for i in range(n):
        item = f'FOODS_1_{i:03d}'
        rows.append(dict(item_id=item, cat_id='FOODS', dept_id='FOODS_1', store_id='CA_1', **dict(zip(labels, (np.arange(days)+i)%5))))
        for week in set(weeks):
            if i == 0 and week == min(weeks):
                continue  # intentionally incomplete price history
            prices.append(dict(store_id='CA_1', item_id=item, wm_yr_wk=week, sell_price=2.5+i))
    pd.DataFrame(rows).to_csv(raw/'sales_train_evaluation.csv', index=False)
    pd.DataFrame(prices).to_csv(raw/'sell_prices.csv', index=False)


def test_prepare(tmp_path):
    raw = tmp_path/'raw'
    fixture(raw)
    out = tmp_path/'out'
    report = prepare(raw, out, sku_count=5)
    sales, stock = load_data(out/'sales.csv', out/'stock.csv')
    assert report['sales_rows'] == 3650 and report['eligible_series'] == 7
    assert report['currency'] == 'USD' and len(stock) == 5
    assert sales.qty.eq(0).any() and sales.date.nunique() == 730
    assert 'FOODS_1_000' not in set(sales.sku_id)
    assert sales.groupby('sku_id').price.nunique().eq(1).all()
    assert stock.lead_time_days.between(1, 23).all()
    out2 = tmp_path/'out2'
    prepare(raw, out2, sku_count=5)
    for name in ('sales.csv', 'stock.csv', 'report.json'):
        assert (out/name).read_bytes() == (out2/name).read_bytes()


def test_insufficient_eligible(tmp_path):
    raw = tmp_path/'raw'
    fixture(raw)
    with pytest.raises(ValueError, match='Only 7 eligible'):
        prepare(raw, tmp_path/'out', sku_count=8)
    assert not (tmp_path/'out').exists()
