"""M5 import contract tests; synthetic fixtures, no real M5 files required."""
import io
import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from backend.app.api import routes
from backend.app.main import create_app


def test_upload_size_boundary():
    n = routes.MAX_FILE_SIZE
    assert n == 20 * 1024 * 1024
    assert len(routes.read_upload(UploadFile(io.BytesIO(b'x' * n), filename='sales.csv')).getvalue()) == n
    with pytest.raises(HTTPException) as exc:
        routes.read_upload(UploadFile(io.BytesIO(b'x' * (n + 1)), filename='sales.csv'))
    assert exc.value.status_code == 413


def test_declared_source_and_default(monkeypatch):
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    monkeypatch.setattr(routes, 'run_import', lambda request, sales, stock, source: {'source': source})
    files = {'sales_file': ('sales.csv', b'x'), 'stock_file': ('stock.csv', b'y')}
    try:
        with TestClient(create_app(engine)) as client:
            for params, expected in [({}, 'user_uploaded'), ({'dataset_source': 'm5_hybrid'}, 'm5_hybrid')]:
                r = client.post('/api/v1/imports', files=files, data=params)
                assert r.status_code == 201 and r.json()['source'] == expected
            assert client.post('/api/v1/imports', files=files, data={'dataset_source': 'unknown'}).status_code == 422
    finally:
        engine.dispose()


def test_m5_source_persisted_and_invalid_import_keeps_it():
    import pandas as pd
    days = pd.date_range('2015-11-25', periods=180)
    sales = pd.DataFrame({'sku_id': 'A', 'date': days.strftime('%Y-%m-%d'),
                          'qty': [i % 5 for i in range(len(days))], 'price': 2.5, 'warehouse': 'CA_1'})
    stock = pd.DataFrame([dict(sku_id='A', name='A', category='FOODS', supplier_id='S1',
                               stock_on_hand=2, on_order=0, lead_time_days=7, moq=1,
                               order_multiple=1, purchase_cost=1.5, as_of_date=days[-1].strftime('%Y-%m-%d'))])
    files = {'sales_file': ('sales.csv', sales.to_csv(index=False).encode()),
             'stock_file': ('stock.csv', stock.to_csv(index=False).encode())}
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    try:
        with TestClient(create_app(engine)) as client:
            r = client.post('/api/v1/imports', files=files, data={'dataset_source': 'm5_hybrid'})
            assert r.status_code == 201, r.text
            assert r.json()['source'] == 'm5_hybrid' and r.json()['forecast_rows'] == 30
            before = client.get('/api/v1/skus').json()
            assert before['import']['source'] == 'm5_hybrid'
            assert client.get('/api/v1/skus/A/forecast').json()['source'] == 'm5_hybrid'
            bad = dict(files, sales_file=('sales.csv', b'bad\n1\n'))
            assert client.post('/api/v1/imports', files=bad).status_code == 422
            assert client.get('/api/v1/skus').json() == before
    finally:
        engine.dispose()
