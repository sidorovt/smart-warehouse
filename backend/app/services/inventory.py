"""StockSight v0.1: periodic replenishment and deterministic risk alerts."""
from pathlib import Path
import math

import numpy as np
import pandas as pd

from ..ml.preprocessing import HORIZON, REVIEW_DAYS, load_data

SERVICE_Z = 1.65


def calculate_replenishment(demand, stock_on_hand, on_order, lead_time_days,
                            moq, order_multiple, daily_error_std,
                            review_days=REVIEW_DAYS):
    """Compute one SKU's recommendation from a full daily point forecast.

    On-order inventory offsets the order quantity. Its arrival date is unknown,
    so the pre-delivery risk deliberately uses on-hand stock only.
    """
    demand = np.asarray(demand, dtype=float)
    if demand.ndim != 1 or len(demand) != HORIZON or not np.isfinite(demand).all() or (demand < 0).any():
        raise ValueError(f'Expected {HORIZON} finite nonnegative daily predictions')
    for value, label, minimum in [(stock_on_hand, 'stock_on_hand', 0),
                                  (on_order, 'on_order', 0),
                                  (lead_time_days, 'lead_time_days', 1),
                                  (moq, 'moq', 1), (order_multiple, 'order_multiple', 1),
                                  (review_days, 'review_days', 1)]:
        if not math.isfinite(value) or value < minimum or int(value) != value:
            raise ValueError(f'{label}: expected integer >= {minimum}')
    if not math.isfinite(daily_error_std) or daily_error_std < 0:
        raise ValueError('daily_error_std must be finite and nonnegative')
    lead = int(lead_time_days)
    coverage = lead + int(review_days)
    if coverage > HORIZON:
        raise ValueError('Lead time + review period exceeds forecast horizon')

    demand_lead = float(demand[:lead].sum())
    demand_coverage = float(demand[:coverage].sum())
    demand_30 = float(demand.sum())
    ss = math.ceil(SERVICE_Z * daily_error_std * math.sqrt(coverage))
    rop = demand_lead + ss
    position = int(stock_on_hand) + int(on_order)
    target = demand_coverage + ss
    raw_q = max(0.0, target - position)
    q = 0 if raw_q == 0 else math.ceil(max(raw_q, moq) / order_multiple) * int(order_multiple)

    cumulative = demand.cumsum()
    exhausted = np.flatnonzero((cumulative >= stock_on_hand) & (cumulative > 0))
    stockout_day = int(exhausted[0]) + 1 if exhausted.size else None
    risk = stockout_day is not None and stockout_day <= lead
    reorder_alert = position <= rop and target > 0
    excess = position > demand_30 + ss
    if risk:
        status = 'stockout_risk'
        reason = 'Прогнозируемое исчерпание остатка до конца срока поставки; даты товара в пути неизвестны.'
    elif q > 0 or reorder_alert:
        status = 'replenish'
        reason = 'Запас требует пополнения или контроля по точке заказа.'
    else:
        status = 'normal'
        reason = 'По расчёту дополнительный заказ сейчас не требуется.'
    return {
        'forecast_30d': demand_30,
        'forecast_lead_time': demand_lead,
        'forecast_coverage': demand_coverage,
        'review_days': int(review_days),
        'coverage_days': coverage,
        'daily_error_std': float(daily_error_std),
        'safety_stock': ss,
        'reorder_point': rop,
        'inventory_position': position,
        'target_stock': target,
        'recommended_qty': q,
        'stockout_day': stockout_day,
        'stockout_risk': bool(risk),
        'reorder_alert': bool(reorder_alert),
        'excess_stock': bool(excess),
        'status': status,
        'reason': reason,
    }


def build_recommendations(stock, forecast, error_stats):
    """Use validated stock and ForecastResult frames; return one row per SKU."""
    stock = stock.copy()
    forecast = forecast.copy()
    error_stats = error_stats.copy()
    if stock.empty or stock['sku_id'].duplicated().any():
        raise ValueError('Expected unique nonempty stock SKU list')
    for frame in (forecast, error_stats):
        if set(frame['sku_id']) != set(stock['sku_id']):
            raise ValueError('SKU sets in stock, forecast and errors must match')
    if error_stats['sku_id'].duplicated().any():
        raise ValueError('Duplicate error statistics SKU')
    forecast['date'] = pd.to_datetime(forecast['date'], errors='raise')
    stock['as_of_date'] = pd.to_datetime(stock['as_of_date'], errors='raise')
    errors = error_stats.set_index('sku_id')
    groups = {sku: g.sort_values('date') for sku, g in forecast.groupby('sku_id')}
    rows = []
    for item in stock.to_dict('records'):
        sku = item['sku_id']
        group = groups[sku].head(HORIZON)
        expected = pd.date_range(item['as_of_date'] + pd.Timedelta(days=1), periods=HORIZON, freq='D')
        if not pd.DatetimeIndex(group['date']).equals(expected):
            raise ValueError(f'{sku}: forecast dates must be 30 consecutive days after stock date')
        result = calculate_replenishment(
            group['p50'], item['stock_on_hand'], item['on_order'], item['lead_time_days'],
            item['moq'], item['order_multiple'], float(errors.loc[sku, 'daily_error_std']),
        )
        rows.append({**item, **result,
                     'due_date': item['as_of_date'] + pd.Timedelta(days=int(item['lead_time_days'])),
                     'order_cost': round(result['recommended_qty'] * float(item['purchase_cost']), 2)})
    report = pd.DataFrame(rows)
    report['stockout_day'] = pd.array(report['stockout_day'], dtype='Int64')
    priority = {'stockout_risk': 0, 'replenish': 1, 'normal': 2}
    return report.sort_values(['status', 'recommended_qty', 'sku_id'],
                              key=lambda col: col.map(priority) if col.name == 'status' else col,
                              ascending=[True, False, True]).reset_index(drop=True)


def main():
    root = Path(__file__).resolve().parents[3]
    _, stock = load_data(root / 'data/sales.csv', root / 'data/stock.csv')
    output = root / 'data/output'
    forecast = pd.read_csv(output / 'forecast.csv', dtype={'sku_id': str})
    errors = pd.read_csv(output / 'error_stats.csv', dtype={'sku_id': str})
    result = build_recommendations(stock, forecast, errors)
    result.to_csv(output / 'recommendations.csv', index=False, encoding='utf-8-sig', date_format='%Y-%m-%d')
    print('StockSight: replenishment complete')
    print(f'SKU: {len(result)}')
    for status in ('stockout_risk', 'replenish', 'normal'):
        print(f'{status}: {(result.status == status).sum()}')
    print(f'Excess stock: {result.excess_stock.sum()}')
    print(f'SKU to order: {(result.recommended_qty > 0).sum()}')
    print(f'Total order units: {result.recommended_qty.sum()}')
    print(f'Total order cost: {result.order_cost.sum():.2f}')
    print(result[['sku_id', 'stock_on_hand', 'safety_stock', 'reorder_point', 'recommended_qty', 'status']].head(10).round(2).to_string(index=False))
    print(f'Output: {output / "recommendations.csv"}')


if __name__ == '__main__':
    main()
