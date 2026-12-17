"""Retrospective inventory simulation; observed sales are a demand proxy."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.app.ml.forecasting import predict_model
from backend.app.ml.features import make_sku_codes
from backend.app.ml.preprocessing import load_data
from backend.app.services.inventory import calculate_replenishment

STRATEGIES = ('mean_28', 'seasonal_naive', 'lightgbm_poisson')


def forecast(name, history, codes):
    if name != 'mean_28':
        return predict_model(name, history, codes)
    means = history.loc[history.date > history.date.max() - pd.Timedelta(days=28)].groupby('sku_id').qty.mean()
    dates = pd.date_range(history.date.max() + pd.Timedelta(days=1), periods=30)
    return pd.DataFrame([(sku, date, float(value)) for sku, value in means.items() for date in dates],
                        columns=['sku_id', 'date', 'prediction'])


def simulate(demand, initial, leads, costs, order_fn, review=7):
    """Orders placed before demand; lead L arrives before demand on day t+L."""
    demand = np.asarray(demand, dtype=np.int64)
    stock = np.array(initial, dtype=np.int64, copy=True)
    leads = np.asarray(leads, dtype=int)
    costs = np.asarray(costs, dtype=float)
    arrivals = np.zeros((len(demand) + int(leads.max()) + 1, len(stock)), dtype=np.int64)
    lost = sold = ordered = lines = stock_days = 0
    value_days = order_cost = 0.0
    for t, actual in enumerate(demand):
        stock += arrivals[t]
        if t % review == 0:
            inbound = arrivals[t+1:].sum(axis=0)
            q = np.asarray(order_fn(t, stock.copy(), inbound), dtype=np.int64)
            if q.shape != stock.shape or (q < 0).any():
                raise ValueError('Invalid order quantities')
            arrivals[t + leads, np.arange(len(stock))] += q
            ordered += int(q.sum())
            lines += int((q > 0).sum())
            order_cost += float(q @ costs)
        served = np.minimum(stock, actual)
        stock -= served
        sold += int(served.sum())
        lost += int((actual - served).sum())
        stock_days += int(stock.sum())
        value_days += float(stock @ costs)
    pending = int(arrivals[len(demand):].sum())
    assert int(np.sum(initial)) + ordered == sold + int(stock.sum()) + pending
    return dict(demand_units=int(demand.sum()), fulfilled_units=sold, lost_units=lost,
                fill_rate_pct=100 * sold / (sold + lost) if sold + lost else None,
                mean_on_hand_units=stock_days / len(demand), mean_on_hand_value=value_days / len(demand),
                holding_cost_22pct_annual=value_days * .22 / 365,
                ordered_units=ordered, order_lines=lines, ordered_value=order_cost,
                ending_on_hand_units=int(stock.sum()), ending_inbound_units=pending)


def run(sales, stock):
    end = sales.date.max()
    start = end - pd.Timedelta(days=29)
    history = sales.loc[sales.date < start]
    calibration = history.loc[history.date >= start - pd.Timedelta(days=30)]
    train = history.loc[history.date < calibration.date.min()]
    skus = stock.sku_id.tolist()
    codes = make_sku_codes(train)
    demand = sales.loc[sales.date >= start].pivot(index='date', columns='sku_id', values='qty')[skus].to_numpy()
    # Synthetic initial stock based only on pre-test sales; ignore final snapshot quantities.
    mean = history.loc[history.date >= start - pd.Timedelta(days=28)].groupby('sku_id').qty.mean().reindex(skus).to_numpy()
    initial = np.ceil(mean * 14).astype(int)
    leads = stock.lead_time_days.to_numpy(dtype=int)
    costs = stock.purchase_cost.to_numpy(dtype=float)
    results = {}
    for name in STRATEGIES:
        print(f'Simulating {name}', flush=True)
        cal = calibration.merge(forecast(name, train, codes), on=['sku_id','date'], validate='one_to_one')
        if len(cal) != len(calibration):
            raise ValueError('Incomplete calibration forecast')
        errors = (cal.qty - cal.prediction).groupby(cal.sku_id).std().reindex(skus).fillna(0).to_numpy()
        def order(t, on_hand, inbound):
            # Observed historical demand is assumed available after each simulated day.
            past = sales.loc[sales.date < start + pd.Timedelta(days=t)]
            pred = forecast(name, past, codes).pivot(index='sku_id', columns='date', values='prediction').loc[skus].to_numpy()
            return [calculate_replenishment(pred[i], on_hand[i], inbound[i], leads[i],
                    stock.moq.iloc[i], stock.order_multiple.iloc[i], errors[i])['recommended_qty'] for i in range(len(skus))]
        results[name] = simulate(demand, initial, leads, costs, order)
    return dict(period_start=str(start.date()), period_end=str(end.date()), sku_count=len(skus),
                assumptions=['Observed sales proxy for demand; uncensored demand unknown',
                             'Synthetic initial stock: 14 days of pre-test mean; no initial inbound',
                             'Same weekly order-up-to policy and service factor for all models',
                             'Full historical demand visible at each review, even if simulated sales lost',
                             'Supplier parameters and costs from synthetic M5 snapshot; not real historical costs',
                             'Poisson chosen in prior experiment; reused test period; exploratory only',
                             'Holding cost 22% annual, end-of-day valuation; no shortage cost assumed'],
                initial_units=int(initial.sum()), strategies=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sales', default='data/m5/processed/sales.csv')
    parser.add_argument('--stock', default='data/m5/processed/stock.csv')
    parser.add_argument('--output', default='data/m5/processed/inventory-simulation.json')
    args = parser.parse_args()
    report = run(*load_data(args.sales, args.stock))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, allow_nan=False)
    output.write_text(text, encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
