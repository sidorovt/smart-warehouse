"""Five business entities and one technical import-metadata table."""
from sqlalchemy import (MetaData, Table, Column, String, Text, Date, BigInteger, Integer,
                        Float, Boolean, JSON, ForeignKey, CheckConstraint)

metadata = MetaData()

sku = Table('sku', metadata,
    Column('sku_id', Text, primary_key=True),
    Column('name', Text, nullable=False), Column('category', Text, nullable=False),
    Column('supplier_id', Text, nullable=False),
    Column('lead_time_days', Integer, nullable=False),
    Column('moq', BigInteger, nullable=False), Column('order_multiple', BigInteger, nullable=False),
    Column('purchase_cost', Float, nullable=False),
    CheckConstraint('lead_time_days BETWEEN 1 AND 23'),
    CheckConstraint('moq > 0 AND order_multiple > 0 AND purchase_cost >= 0'))


def sku_fk():
    return Column('sku_id', Text, ForeignKey('sku.sku_id', ondelete='CASCADE'), primary_key=True)

sales_daily = Table('sales_daily', metadata, sku_fk(),
    Column('date', Date, primary_key=True), Column('warehouse', Text, primary_key=True),
    Column('qty', BigInteger, nullable=False), Column('price', Float, nullable=False),
    CheckConstraint('qty >= 0 AND price >= 0'))
stock_daily = Table('stock_daily', metadata, sku_fk(), Column('as_of_date', Date, primary_key=True),
    Column('stock_on_hand', BigInteger, nullable=False), Column('on_order', BigInteger, nullable=False),
    CheckConstraint('stock_on_hand >= 0 AND on_order >= 0'))
forecast_daily = Table('forecast_daily', metadata, sku_fk(), Column('date', Date, primary_key=True),
    Column('p10', Float, nullable=False), Column('p50', Float, nullable=False), Column('p90', Float, nullable=False),
    CheckConstraint('p10 >= 0 AND p10 <= p50 AND p50 <= p90'))
replenishment_recommendation = Table('replenishment_recommendation', metadata, sku_fk(),
    Column('forecast_30d', Float, nullable=False), Column('forecast_lead_time', Float, nullable=False),
    Column('forecast_coverage', Float, nullable=False), Column('review_days', Integer, nullable=False),
    Column('coverage_days', Integer, nullable=False), Column('daily_error_std', Float, nullable=False),
    Column('test_wape', Float, nullable=True), Column('safety_stock', BigInteger, nullable=False),
    Column('reorder_point', Float, nullable=False), Column('inventory_position', BigInteger, nullable=False),
    Column('target_stock', Float, nullable=False), Column('recommended_qty', BigInteger, nullable=False),
    Column('stockout_day', Integer, nullable=True), Column('stockout_risk', Boolean, nullable=False),
    Column('reorder_alert', Boolean, nullable=False), Column('excess_stock', Boolean, nullable=False),
    Column('status', String(20), nullable=False), Column('reason', Text, nullable=False),
    Column('due_date', Date, nullable=False), Column('order_cost', Float, nullable=False),
    CheckConstraint('recommended_qty >= 0 AND safety_stock >= 0 AND order_cost >= 0'),
    CheckConstraint("status IN ('stockout_risk', 'replenish', 'normal')"))
import_state = Table('import_state', metadata, Column('id', Integer, primary_key=True),
    Column('import_id', String(36), nullable=False), Column('source', String(30), nullable=False),
    Column('imported_at', Text, nullable=False), Column('metrics', JSON, nullable=False),
    Column('sku_count', Integer, nullable=False), Column('sales_rows', Integer, nullable=False),
    Column('forecast_rows', Integer, nullable=False), CheckConstraint('id = 1'))
