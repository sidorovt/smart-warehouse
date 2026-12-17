from pathlib import Path

import numpy as np
import pandas as pd


# Настройки генерации
SEED = 42
HISTORY_DAYS = 365
WAREHOUSE = "WH-001"

END_DATE = pd.Timestamp("2026-12-02")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"

rng = np.random.default_rng(SEED)


# Справочник товаров
PRODUCTS = {
    "Молочная продукция": [
        "Молоко 1 л",
        "Кефир 1 л",
        "Йогурт 150 г",
        "Сыр 200 г",
        "Сметана 300 г",
    ],
    "Бакалея": [
        "Рис 900 г",
        "Гречка 800 г",
        "Макароны 450 г",
        "Сахар 1 кг",
        "Мука 2 кг",
    ],
    "Напитки": [
        "Вода 1.5 л",
        "Апельсиновый сок 1 л",
        "Яблочный сок 1 л",
        "Лимонад 1 л",
        "Минеральная вода 0.5 л",
    ],
    "Чай и кофе": [
        "Кофе зерновой 250 г",
        "Кофе растворимый 100 г",
        "Чай чёрный 100 г",
        "Чай зелёный 100 г",
        "Какао 200 г",
    ],
    "Сладости": [
        "Шоколад молочный 90 г",
        "Печенье 300 г",
        "Вафли 200 г",
        "Конфеты 250 г",
        "Шоколад тёмный 90 г",
    ],
    "Бытовые товары": [
        "Мыло 100 г",
        "Шампунь 400 мл",
        "Зубная паста 100 мл",
        "Средство для мытья посуды",
        "Бумажные полотенца",
    ],
}


def generate_data():
    sales_records = []
    stock_records = []

    dates = pd.date_range(
        end=END_DATE,
        periods=HISTORY_DAYS,
        freq="D",
    )

    sku_number = 0

    for category, products in PRODUCTS.items():

        for product_name in products:

            sku_number += 1
            sku_id = f"SKU-{sku_number:03d}"

            base_demand = int(rng.integers(8, 45))
            price = int(rng.integers(70, 650))
            purchase_cost = round(price * 0.65, 2)

            lead_time = int(rng.integers(3, 11))

            order_multiple = int(
                rng.choice([5, 10, 20])
            )

            moq = order_multiple * int(
                rng.integers(1, 4)
            )

            supplier_id = (
                f"SUP-{(sku_number - 1) % 6 + 1:02d}"
            )

            # Разные профили спроса
            demand_profile = sku_number % 4

            product_sales = []

            # История ежедневных продаж
            for day_number, date in enumerate(dates):

                progress = day_number / (HISTORY_DAYS - 1)

                trend = 1.0
                seasonality = 1.0

                if demand_profile == 1:
                    # Недельная сезонность
                    seasonality = (
                        1.35 if date.day_of_week >= 5 else 0.90
                    )

                elif demand_profile == 2:
                    # Растущий спрос
                    trend = 0.75 + 0.65 * progress

                elif demand_profile == 3:
                    # Падающий спрос
                    trend = 1.35 - 0.60 * progress

                expected_demand = max(
                    0.1,
                    base_demand * trend * seasonality,
                )

                qty = int(rng.poisson(expected_demand))

                product_sales.append(qty)

                sales_records.append({
                    "sku_id": sku_id,
                    "date": date.strftime("%Y-%m-%d"),
                    "qty": qty,
                    "price": price,
                    "warehouse": WAREHOUSE,
                })

            # Синтетические остатки
            recent_demand = float(
                np.mean(product_sales[-28:])
            )

            stock_scenario = sku_number % 5

            if stock_scenario == 0:
                # Высокий риск дефицита
                stock_on_hand = int(
                    recent_demand * lead_time * 0.4
                )

            elif stock_scenario == 1:
                # Необходимо пополнение
                stock_on_hand = int(
                    recent_demand * (lead_time + 2)
                )

            elif stock_scenario == 2:
                # Избыточный запас
                stock_on_hand = int(
                    recent_demand * 50
                )

            else:
                # Нормальный запас
                stock_on_hand = int(
                    recent_demand * (lead_time + 14)
                )

            on_order = 0

            if stock_scenario in (3, 4):
                on_order = int(
                    rng.integers(0, 4)
                ) * order_multiple

            stock_records.append({
                "sku_id": sku_id,
                "name": product_name,
                "category": category,
                "supplier_id": supplier_id,
                "stock_on_hand": stock_on_hand,
                "on_order": on_order,
                "lead_time_days": lead_time,
                "moq": moq,
                "order_multiple": order_multiple,
                "purchase_cost": purchase_cost,
                "as_of_date": END_DATE.strftime("%Y-%m-%d"),
            })

    sales_df = pd.DataFrame(sales_records)
    stock_df = pd.DataFrame(stock_records)

    return sales_df, stock_df


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    sales_df, stock_df = generate_data()

    sales_path = DATA_DIR / "sales.csv"
    stock_path = DATA_DIR / "stock.csv"

    sales_df.to_csv(
        sales_path,
        index=False,
        encoding="utf-8-sig",
    )

    stock_df.to_csv(
        stock_path,
        index=False,
        encoding="utf-8-sig",
    )

    print("=" * 50)
    print("StockSight: demo dataset generated")
    print("=" * 50)

    print(f"Products: {len(stock_df)}")
    print(f"Sales records: {len(sales_df)}")
    print(f"History days: {HISTORY_DAYS}")

    print(f"Start date: {sales_df['date'].min()}")
    print(f"End date: {sales_df['date'].max()}")

    print(f"Sales file: {sales_path}")
    print(f"Stock file: {stock_path}")

    print("\nSales preview:")
    print(sales_df.head())

    print("\nStock preview:")
    print(
        stock_df[
            ["sku_id", "name", "stock_on_hand", "lead_time_days"]
        ].head()
    )


if __name__ == "__main__":
    main()
