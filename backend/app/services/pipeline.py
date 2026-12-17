"""Calculate first, then replace the current dataset atomically."""
from datetime import datetime, timezone
from uuid import uuid4
import numpy as np
import pandas as pd
from sqlalchemy import delete, insert, text
from ..ml.preprocessing import load_data
from ..ml.forecasting import run_forecasting
from .inventory import build_recommendations
from ..models import sku, sales_daily, stock_daily, forecast_daily, replenishment_recommendation, import_state


def records(frame, table):
    # Convert pandas/numpy scalars to native Python values for the database driver.
    result = []
    for row in frame[[c.name for c in table.columns]].to_dict('records'):
        result.append({k: (None if pd.isna(v) else v.date() if isinstance(v, pd.Timestamp)
                           else v.item() if isinstance(v, np.generic) else v) for k, v in row.items()})
    return result


def import_dataset(engine, sales_source, stock_source, source):
    sales, stock, quality = load_data(sales_source, stock_source, repair=True, return_report=True)
    ml = run_forecasting(sales)
    rec = build_recommendations(stock, ml.forecast, ml.error_stats).merge(
        ml.error_stats[['sku_id', 'test_wape']], on='sku_id', validate='one_to_one')
    state = dict(id=1, import_id=str(uuid4()), source=source,
                 imported_at=datetime.now(timezone.utc).isoformat(), metrics={**ml.metrics, "data_quality": quality},
                 sku_count=len(stock), sales_rows=len(sales), forecast_rows=len(ml.forecast))
    payload = [(sku, records(stock, sku)), (sales_daily, records(sales, sales_daily)),
               (stock_daily, records(stock, stock_daily)), (forecast_daily, records(ml.forecast, forecast_daily)),
               (replenishment_recommendation, records(rec, replenishment_recommendation))]
    with engine.begin() as conn:
        if conn.dialect.name == 'postgresql':
            # Serialize dataset replacement across processes, not the ML calculation.
            conn.execute(text('SELECT pg_advisory_xact_lock(739128451)'))
        for table in (import_state, replenishment_recommendation, forecast_daily, stock_daily, sales_daily, sku):
            conn.execute(delete(table))
        for table, rows in payload:
            for i in range(0, len(rows), 1000):
                conn.execute(insert(table), rows[i:i+1000])
        conn.execute(insert(import_state), state)
    return {k: v for k, v in state.items() if k != 'id'} | {'status': 'ok'}
