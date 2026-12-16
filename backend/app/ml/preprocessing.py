from pathlib import Path

import numpy as np
import pandas as pd

SALES_COLUMNS = ["sku_id", "date", "qty", "price", "warehouse"]
STOCK_COLUMNS = [
    "sku_id", "name", "category", "supplier_id", "stock_on_hand",
    "on_order", "lead_time_days", "moq", "order_multiple",
    "purchase_cost", "as_of_date",
]
MIN_HISTORY = 180
HORIZON = 30
REVIEW_DAYS = 7


def check_columns(df, columns, label, nullable=()):
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"{label}: нет столбцов {sorted(missing)}")
    if df.empty:
        raise ValueError(f"{label}: пустой файл")
    df = df[columns].copy()
    if df.drop(columns=list(nullable)).isna().any().any():
        raise ValueError(f"{label}: обнаружены пропуски")
    for col in columns:
        df[col] = df[col].astype("string").str.strip().replace("", pd.NA)
        if col not in nullable and df[col].isna().any():
            raise ValueError(f"{label}: пустые значения в {col}")
    return df


def parse_number(df, column, minimum=0, integer=False):
    values = pd.to_numeric(df[column], errors="coerce").astype(float)
    if not np.isfinite(values).all() or (values < minimum).any():
        raise ValueError(f"{column}: требуется число >= {minimum}")
    if integer and ((values % 1 != 0) | (values >= 2**63)).any():
        raise ValueError(f"{column}: требуется целое число в диапазоне int64")
    df[column] = values.astype("int64") if integer else values


def parse_date(df, column):
    values = pd.to_datetime(df[column], format="%Y-%m-%d", errors="coerce")
    if values.isna().any():
        raise ValueError(f"{column}: требуется дата YYYY-MM-DD")
    df[column] = values


def validate_data(sales, stock, *, repair=False, return_report=False):
    input_rows = len(sales)
    sales = check_columns(sales, SALES_COLUMNS, "sales.csv", nullable=("qty", "price") if repair else ())
    stock = check_columns(stock, STOCK_COLUMNS, "stock.csv")

    parse_date(sales, "date")
    parse_date(stock, "as_of_date")
    if repair:
        for col in ("qty", "price"):
            raw = sales[col]
            numeric = pd.to_numeric(raw, errors="coerce").astype(float)
            bad = raw.notna() & (~np.isfinite(numeric) | (numeric < 0))
            if col == "qty":
                bad |= raw.notna() & ((numeric % 1 != 0) | (numeric >= 2**63))
            if bad.any():
                raise ValueError(f"{col}: недопустимое числовое значение")
            sales[col] = numeric
    else:
        parse_number(sales, "qty", integer=True)
        parse_number(sales, "price")
    for col in ["stock_on_hand", "on_order"]:
        parse_number(stock, col, integer=True)
    for col in ["lead_time_days", "moq", "order_multiple"]:
        parse_number(stock, col, minimum=1, integer=True)
    parse_number(stock, "purchase_cost")

    if sales["warehouse"].nunique() != 1:
        raise ValueError("MVP поддерживает только один склад")
    if sales.duplicated(["sku_id", "date", "warehouse"]).any():
        raise ValueError("sales.csv: дубли SKU + дата + склад")
    if stock["sku_id"].duplicated().any():
        raise ValueError("stock.csv: дубли SKU")
    if set(sales["sku_id"]) != set(stock["sku_id"]):
        raise ValueError("Наборы SKU в sales.csv и stock.csv различаются")
    if (stock["lead_time_days"] > HORIZON - REVIEW_DAYS).any():
        raise ValueError("Срок поставки не должен превышать 23 дня")
    if stock["as_of_date"].nunique() != 1:
        raise ValueError("Остатки должны относиться к одной дате")

    snapshot = stock["as_of_date"].iloc[0]
    repairs = []
    for sku, group in sales.groupby("sku_id"):
        dates = group["date"].sort_values()
        if len(dates) < MIN_HISTORY:
            raise ValueError(f"{sku}: необходимо минимум {MIN_HISTORY} дней")
        if dates.iloc[-1] != snapshot:
            raise ValueError(f"{sku}: дата последних продаж не совпадает с остатками")
        if not repair and not dates.diff().dropna().eq(pd.Timedelta(days=1)).all():
            raise ValueError(f"{sku}: отсутствуют дни в истории продаж")

        if repair:
            idx = pd.date_range(dates.iloc[0], snapshot, freq="D")
            if len(idx) > 2 * len(group):
                raise ValueError(f"{sku}: слишком большой разрыв истории")
            g = group.set_index("date").reindex(idx)
            added = len(g) - len(group)
            missing = g[["qty", "price"]].isna()
            affected = missing.any(axis=1)
            # Only short internal gaps, at most 5% of the series.
            runs = affected.groupby((~affected).cumsum()).sum()
            if affected.sum() > 0.05 * len(g) or runs.max() > 3:
                raise ValueError(f"{sku}: слишком много пропусков (лимит 5%, подряд 3 дня)")
            if affected.iloc[0] or affected.iloc[-1]:
                raise ValueError(f"{sku}: пропуски на границах истории")
            for col in ("qty", "price"):
                g[col] = g[col].interpolate(method="linear", limit_area="inside")
            g["qty"] = g["qty"].round()
            g["sku_id"] = sku
            g["warehouse"] = group["warehouse"].iloc[0]
            g.index.name = "date"
            repairs.append((g.reset_index(), {"sku_id": str(sku), "added_dates": int(added),
                "imputed_qty": int(missing["qty"].sum()), "imputed_price": int(missing["price"].sum()),
                "affected_dates": [d.strftime("%Y-%m-%d") for d in g.index[affected]]}))
    if repair:
        sales = pd.concat([g for g, _ in repairs], ignore_index=True)
        parse_number(sales, "qty", integer=True)
        parse_number(sales, "price")
    sales = sales.sort_values(["sku_id", "date"]).reset_index(drop=True)
    stock = stock.sort_values("sku_id").reset_index(drop=True)
    if return_report:
        details = [r for _, r in repairs if r["affected_dates"]]
        eda = build_eda(sales, stock)
        report = {"input_sales_rows": int(input_rows), "output_sales_rows": len(sales),
                  "added_dates": sum(r["added_dates"] for r in details),
                  "imputed_qty": sum(r["imputed_qty"] for r in details),
                  "imputed_price": sum(r["imputed_price"] for r in details),
                  "repaired_skus": len(details), "repairs": details,
                  "outliers_iqr": int(eda["outliers_iqr"].sum()),
                  "zero_sales_days": int(sales["qty"].eq(0).sum()),
                  "snapshot_zero_stock_skus": int(stock["stock_on_hand"].eq(0).sum()),
                  "historical_stockout_status": "unknown_no_daily_stock_history",
                  "outlier_policy": "flag_only", "imputation_policy": "internal_linear_max_3_days_5pct"}
        return sales, stock, report
    return sales, stock


def load_data(sales_source, stock_source, *, repair=False, return_report=False):
    sales = pd.read_csv(sales_source, dtype=str, encoding="utf-8-sig")
    stock = pd.read_csv(stock_source, dtype=str, encoding="utf-8-sig")
    return validate_data(sales, stock, repair=repair, return_report=return_report)


def build_eda(sales, stock):
    stats = sales.groupby("sku_id")["qty"].agg(
        total_sales="sum", avg_daily="mean", std_daily="std",
        min_daily="min", max_daily="max",
    ).reset_index()
    grouped = sales.groupby("sku_id")["qty"]
    q1 = grouped.transform("quantile", q=0.25)
    q3 = grouped.transform("quantile", q=0.75)
    iqr = q3 - q1
    flagged = (sales["qty"] < q1 - 1.5 * iqr) | (sales["qty"] > q3 + 1.5 * iqr)
    outliers = flagged.groupby(sales["sku_id"]).sum().rename("outliers_iqr")
    stats = stats.merge(outliers, on="sku_id")
    stats = stats.merge(stock[["sku_id", "name", "stock_on_hand"]], on="sku_id")
    stats["days_of_stock"] = stats["stock_on_hand"] / stats["avg_daily"].replace(0, np.nan)
    stats["cv"] = stats["std_daily"] / stats["avg_daily"].replace(0, np.nan)
    return stats.sort_values("total_sales", ascending=False).reset_index(drop=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    sales, stock = load_data(root / "data/sales.csv", root / "data/stock.csv")
    report = build_eda(sales, stock)
    print("StockSight: data validation OK")
    print(f"SKU: {len(stock)} | Sales rows: {len(sales)}")
    print(f"Period: {sales['date'].min():%Y-%m-%d} - {sales['date'].max():%Y-%m-%d}")
    print(f"Total units sold: {sales['qty'].sum()}")
    print(f"Zero-sale days: {sales['qty'].eq(0).sum()}")
    print(f"Potential outliers (IQR): {report['outliers_iqr'].sum()}")
    print("\nTop 5 products by sales:")
    print(report[["sku_id", "name", "total_sales", "avg_daily", "days_of_stock", "cv"]].head().round(2).to_string(index=False))
