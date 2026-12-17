import random

from locust import HttpUser, task, between


class ProcurementUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        response = self.client.get(
            "/api/v1/skus",
            name="GET /skus [setup]",
        )
        response.raise_for_status()

        items = response.json()["items"]

        self.sku_ids = [
            item["sku_id"] for item in items
        ]

        self.order_ids = [
            item["sku_id"]
            for item in items
            if item["recommended_qty"] > 0
        ]

        if not self.sku_ids:
            raise RuntimeError("Dataset is empty")

    @task(4)
    def recommendations(self):
        self.client.get(
            "/api/v1/recommendations",
            name="GET /recommendations",
        )

    @task(3)
    def skus(self):
        self.client.get(
            "/api/v1/skus",
            name="GET /skus",
        )

    @task(2)
    def forecast(self):
        sku_id = random.choice(self.sku_ids)

        self.client.get(
            f"/api/v1/skus/{sku_id}/forecast",
            name="GET /skus/{sku_id}/forecast",
        )

    @task(1)
    def export_orders(self):
        if not self.order_ids:
            return

        selected = random.sample(
            self.order_ids,
            min(10, len(self.order_ids)),
        )

        self.client.post(
            "/api/v1/orders/export?format=xlsx",
            json={"sku_ids": selected},
            name="POST /orders/export XLSX",
        )
