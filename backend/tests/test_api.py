"""Portable API tests; set STOCKSIGHT_TEST_POSTGRES=1 for real PostgreSQL.
PostgreSQL tests use a unique temporary schema, never the application's tables.
"""
import csv
import io
import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema, CreateTable
from sqlalchemy.dialects import postgresql
from backend.app.database import ROOT, make_engine
from backend.app.main import create_app
from backend.app.models import metadata


@pytest.fixture(scope='module')
def engine():
    if os.getenv('STOCKSIGHT_TEST_POSTGRES') == '1':
        base = make_engine()
        schema = 'ss_test_' + uuid4().hex
        with base.begin() as conn:
            conn.execute(CreateSchema(schema))
        try:
            yield base.execution_options(schema_translate_map={None: schema})
        finally:
            with base.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
            base.dispose()
    else:
        db = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
        @event.listens_for(db, 'connect')
        def enable_fk(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
        finally:
            db.dispose()


@pytest.fixture(scope='module')
def client(engine):
    with TestClient(create_app(engine)) as c:
        yield c


@pytest.fixture(scope='module')
def imported(client):
    r = client.post('/api/v1/imports/demo')
    assert r.status_code == 201, r.text
    return r.json()


def test_postgres_ddl_compiles():
    for table in metadata.sorted_tables:
        assert 'CREATE TABLE' in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_health(client, engine):
    r = client.get('/api/v1/health')
    assert r.status_code == 200
    assert r.json()['database'] == engine.dialect.name


def test_demo_import(imported):
    assert imported['sku_count'] == 30
    assert imported['sales_rows'] == 10950
    assert imported['forecast_rows'] == 2700
    assert imported['source'] == 'synthetic_demo'
    assert imported['metrics']['data_quality']['added_dates'] == 0
    assert imported['metrics']['data_quality']['output_sales_rows'] == 10950


def test_catalog(client, imported):
    r = client.get('/api/v1/skus').json()
    assert len(r['items']) == 30
    assert r['import']['import_id'] == imported['import_id']
    assert r['summary']['sku_count'] == 30
    assert sum(r['summary'][key] for key in ('stockout_risk_count', 'replenish_count', 'normal_count')) == 30


def test_forecast(client, imported):
    r = client.get('/api/v1/skus/SKU-001/forecast')
    assert r.status_code == 200
    data = r.json()
    assert len(data['history']) == 365 and len(data['forecast']) == 90
    assert all(0 <= x['p10'] <= x['p50'] <= x['p90'] for x in data['forecast'])
    assert client.get('/api/v1/skus/unknown/forecast').status_code == 404


def test_recommendations_and_export(client, imported):
    r = client.get('/api/v1/recommendations').json()
    item = next(i for i in r['items'] if i['recommended_qty'] > 0)
    response = client.post('/api/v1/orders/export', json={'sku_ids': [item['sku_id']]})
    assert response.status_code == 200
    assert 'attachment' in response.headers['content-disposition']
    rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    assert len(rows) == 1 and int(rows[0]['qty']) == item['recommended_qty']
    assert set(rows[0]) == {'sku_id', 'qty', 'supplier_id', 'due_date'}
    assert client.post('/api/v1/orders/export', json={'sku_ids': ['missing']}).status_code == 404
    assert client.post('/api/v1/orders/export', json={'sku_ids': []}).status_code == 422


def test_invalid_import_preserves_data(client, imported):
    before = client.get('/api/v1/skus').json()
    r = client.post('/api/v1/imports', files={'sales_file': ('sales.csv', b'bad\n1\n'),
                  'stock_file': ('stock.csv', (ROOT / 'data/stock.csv').read_bytes())})
    assert r.status_code == 422
    assert client.get('/api/v1/skus').json() == before


def test_valid_upload_replaces_dataset(client, imported):
    before = client.get('/api/v1/skus').json()['import']['import_id']
    r = client.post('/api/v1/imports', files={k + '_file': (k + '.csv', (ROOT / f'data/{k}.csv').read_bytes())
                                              for k in ('sales', 'stock')})
    assert r.status_code == 201, r.text
    assert r.json()['source'] == 'user_uploaded' and r.json()['import_id'] != before
    result = client.get('/api/v1/skus').json()
    assert len(result['items']) == 30 and result['import']['import_id'] == r.json()['import_id']


def test_xlsx_import_and_export(client, imported):
    from openpyxl import Workbook, load_workbook
    from datetime import date
    def excel(name):
        book = Workbook()
        for i, row in enumerate(csv.reader(io.StringIO((ROOT / f'data/{name}.csv').read_text(encoding='utf-8-sig')))):
            if i == 0:
                header = row
            else:
                row = [date.fromisoformat(v) if k in ('date', 'as_of_date') else v for k, v in zip(header, row)]
            book.active.append(row)
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()
    for sales_format in ('csv', 'xlsx'):
        sales = excel('sales') if sales_format == 'xlsx' else (ROOT / 'data/sales.csv').read_bytes()
        r = client.post('/api/v1/imports', files={'sales_file': ('sales.' + sales_format, sales), 'stock_file': ('stock.xlsx', excel('stock'))})
        assert r.status_code == 201, r.text
        assert r.json()['sales_rows'] == 10950
    item = next(x for x in client.get('/api/v1/recommendations').json()['items'] if x['recommended_qty'] > 0)
    r = client.post('/api/v1/orders/export?format=xlsx', json={'sku_ids': [item['sku_id']]})
    assert r.status_code == 200
    assert 'stocksight_order.xlsx' in r.headers['content-disposition']
    book = load_workbook(io.BytesIO(r.content))
    rows = list(book.active.values)
    assert rows[0] == ('sku_id', 'qty', 'supplier_id', 'due_date')
    assert rows[1][:3] == (item['sku_id'], item['recommended_qty'], item['supplier_id'])
    assert rows[1][3].date().isoformat() == item['due_date']
    book.close()


def test_invalid_xlsx_preserves_data(client, imported):
    before = client.get('/api/v1/skus').json()
    r = client.post('/api/v1/imports', files={'sales_file': ('sales.xlsx', b'not excel'), 'stock_file': ('stock.csv', (ROOT / 'data/stock.csv').read_bytes())})
    assert r.status_code == 422
    assert client.get('/api/v1/skus').json() == before


def test_excel_formula_keeps_previous_import(client, imported):
    from openpyxl import Workbook
    book = Workbook()
    book.active.append(['sku_id', 'qty'])
    book.active.append(['SKU-001', '=1+2'])
    buf = io.BytesIO()
    book.save(buf)
    before = client.get('/api/v1/skus').json()
    response = client.post('/api/v1/imports', files={
        'sales_file': ('sales.xlsx', buf.getvalue()),
        'stock_file': ('stock.csv', (ROOT / 'data/stock.csv').read_bytes())})
    assert response.status_code == 422
    assert 'Формулы' in response.json()['detail']
    assert client.get('/api/v1/skus').json() == before


def test_targeted_reads_and_catalog_contract(client, imported, engine):
    catalog = client.get('/api/v1/skus').json()
    assert client.get('/api/v1/recommendations').json() == catalog
    item = next(x for x in catalog['items'] if x['recommended_qty'] > 0)
    statements = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        if 'JOIN' in statement.upper() and 'replenishment_recommendation' in statement:
            statements.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        response = client.get(f"/api/v1/skus/{item['sku_id']}/forecast")
        assert response.status_code == 200
        assert response.json()['sku'] == item
        response = client.post('/api/v1/orders/export', json={'sku_ids': [item['sku_id']] * 2})
        assert response.status_code == 200
        assert len(list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))) == 1
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    assert len(statements) == 2
    assert all('WHERE' in s.upper() and ' IN (' in s.upper() for s in statements)

@pytest.mark.parametrize('fmt', ['csv', 'xlsx'])
def test_manager_review_matches_export(client, imported, fmt):
    catalog = client.get('/api/v1/skus').json()
    selected = [x for x in catalog['items'] if x['recommended_qty'] > 0][:2]
    version = catalog['import']['import_id']
    assert len(selected) == 2
    body = {'sku_ids': [x['sku_id'] for x in selected], 'import_id': version}
    url = '/api/v1/orders/export?format=' + fmt
    assert client.post(url, json={**body, 'import_id': 'old'}).status_code == 409
    response = client.post(url, json=body)
    assert response.status_code == 200
    if fmt == 'csv':
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))[1:]
    else:
        from openpyxl import load_workbook
        rows = list(load_workbook(io.BytesIO(response.content)).active.values)[1:]
    assert [(r[0], int(r[1]), r[2], str(r[3])[:10]) for r in rows] == [
        (x['sku_id'], x['recommended_qty'], x['supplier_id'], x['due_date']) for x in selected]
