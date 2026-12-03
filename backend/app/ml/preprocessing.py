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


def check_columns(df, columns, label):
    missing = set(columns) - set(df.columns)
    if missing:
        raise ValueError(f"{label}: нет столбцов {sorted(missing)}")
    if df.empty:
        raise ValueError(f"{label}: пустой файл")
    df = df[columns].copy()
    if df.isna().any().any():
        raise ValueError(f"{label}: обнаружены пропуски")
    for col in columns:
        df[col] = df[col].astype(str).str.strip()
        if df[col].eq("").any():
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


def validate_data(sales, stock):
    sales = check_columns(sales, SALES_COLUMNS, "sales.csv")
    stock = check_columns(stock, STOCK_COLUMNS, "stock.csv")

    parse_date(sales, "date")
    parse_date(stock, "as_of_date")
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
    for sku, group in sales.groupby("sku_id"):
        dates = group["date"].sort_values()
        if len(dates) < MIN_HISTORY:
            raise ValueError(f"{sku}: необходимо минимум {MIN_HISTORY} дней")
        if dates.iloc[-1] != snapshot:
            raise ValueError(f"{sku}: дата последних продаж не совпадает с остатками")
        if not dates.diff().dropna().eq(pd.Timedelta(days=1)).all():
            raise ValueError(f"{sku}: отсутствуют дни в истории продаж")

    sales = sales.sort_values(["sku_id", "date"]).reset_index(drop=True)
    stock = stock.sort_values("sku_id").reset_index(drop=True)
    return sales, stock


def load_data(sales_source, stock_source):
    sales = pd.read_csv(sales_source, dtype=str, encoding="utf-8-sig")
    stock = pd.read_csv(stock_source, dtype=str, encoding="utf-8-sig")
    return validate_data(sales, stock)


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
