"""REST API; reads persisted results, never trains on GET requests."""
import csv
import io
from datetime import datetime, date
from zipfile import ZipFile, BadZipFile
from openpyxl import load_workbook, Workbook
from typing import Literal
from contextlib import contextmanager
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from ..database import ROOT
from ..models import sku, sales_daily, stock_daily, forecast_daily, replenishment_recommendation as rec, import_state
from ..schemas import ExportRequest
from ..services.pipeline import import_dataset

router = APIRouter(prefix='/api/v1')
MAX_FILE_SIZE = 20 * 1024 * 1024


@contextmanager
def read_connection(request):
    with request.app.state.engine.connect() as conn:
        if conn.dialect.name == 'postgresql':
            conn = conn.execution_options(isolation_level='REPEATABLE READ')
        with conn.begin():
            yield conn


def rows(conn, stmt):
    return [dict(row) for row in conn.execute(stmt).mappings()]


def state(conn):
    item = conn.execute(select(import_state)).mappings().first()
    return {k: v for k, v in item.items() if k != 'id'} if item else None


def recommendations(conn, sku_ids=None):
    stmt = (select(sku, stock_daily.c.as_of_date, stock_daily.c.stock_on_hand,
                             stock_daily.c.on_order, *[c for c in rec.c if c.name != 'sku_id'])
                .select_from(sku.join(stock_daily).join(rec)))
    if sku_ids is not None:
        stmt = stmt.where(sku.c.sku_id.in_(sku_ids))
    data = rows(conn, stmt)
    priority = {'stockout_risk': 0, 'replenish': 1, 'normal': 2}
    return sorted(data, key=lambda x: (priority[x['status']], -x['recommended_qty'], x['sku_id']))


def summary(items):
    return dict(sku_count=len(items), stockout_risk_count=sum(i['stockout_risk'] for i in items),
                replenish_count=sum(i['status'] == 'replenish' for i in items),
                normal_count=sum(i['status'] == 'normal' for i in items),
                excess_stock_count=sum(i['excess_stock'] for i in items),
                sku_to_order=sum(i['recommended_qty'] > 0 for i in items),
                total_order_units=sum(i['recommended_qty'] for i in items),
                total_order_cost=round(sum(i['order_cost'] for i in items), 2))


def run_import(request, sales, stock, source):
    if not request.app.state.import_lock.acquire(blocking=False):
        raise HTTPException(409, 'Импорт уже выполняется')
    try:
        return import_dataset(request.app.state.engine, sales, stock, source)
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        request.app.state.import_lock.release()


def read_upload(file):
    extension = (file.filename or '').lower().rsplit('.', 1)[-1]
    if extension not in ('csv', 'xlsx'):
        raise HTTPException(422, 'Поддерживаются CSV и XLSX')
    contents = file.file.read(MAX_FILE_SIZE + 1)
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(413, 'Максимальный размер каждого файла — 20 МиБ')
    if extension == 'csv':
        return io.BytesIO(contents)
    # Normalize Excel into the existing CSV validation pipeline.
    workbook = None
    try:
        with ZipFile(io.BytesIO(contents)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 256 * 1024 * 1024:
                raise HTTPException(413, 'Слишком большой распакованный XLSX')
        workbook = load_workbook(io.BytesIO(contents), read_only=True, data_only=False, keep_links=False)
        sheet = workbook.worksheets[0]
        if sheet.max_column and sheet.max_column > 100:
            raise ValueError('Слишком много столбцов')
        out = io.StringIO(newline='')
        writer = csv.writer(out)
        for row in sheet.iter_rows():
            if any(cell.data_type in ('f', 'e') for cell in row):
                raise ValueError('Формулы и ошибки Excel не поддерживаются; вставьте значения')
            values = [cell.value for cell in row]
            if all(v is None for v in values):
                continue
            writer.writerow([v.date().isoformat() if isinstance(v, datetime) and v.time() == datetime.min.time()
                             else v.isoformat() if isinstance(v, date) else v for v in values])
        return io.BytesIO(out.getvalue().encode('utf-8'))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, 'Некорректный XLSX: ' + str(exc)[:200]) from exc
    finally:
        if workbook is not None:
            workbook.close()


@router.get('/health')
def health(request: Request):
    try:
        with read_connection(request) as conn:
            conn.execute(text('SELECT 1'))
            return {'status': 'ok', 'service': 'StockSight Backend', 'database': conn.dialect.name,
                    'dataset_loaded': state(conn) is not None}
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'База данных недоступна') from exc


@router.post('/imports', status_code=201)
def upload(request: Request, sales_file: UploadFile = File(...), stock_file: UploadFile = File(...),
           dataset_source: Literal['user_uploaded', 'm5_hybrid'] = Form('user_uploaded')):
    # Declared by the uploader, not verified against the original M5 dataset.
    return run_import(request, read_upload(sales_file), read_upload(stock_file), dataset_source)


@router.post('/imports/demo', status_code=201)
def import_demo(request: Request):
    sales, stock = ROOT / 'data/sales.csv', ROOT / 'data/stock.csv'
    if not sales.is_file() or not stock.is_file():
        raise HTTPException(404, 'Сначала запусти scripts/generate_demo_data.py')
    return run_import(request, sales, stock, 'synthetic_demo')


@router.get('/skus')
def list_skus(request: Request):
    with read_connection(request) as conn:
        items = recommendations(conn)
        payload = {'items': items, 'summary': summary(items), 'import': state(conn)}
    # Encode only dates in rows; database values otherwise are JSON primitives.
    for item in items:
        for key in ('as_of_date', 'due_date'):
            item[key] = item[key].isoformat()
    return JSONResponse(payload)


@router.get('/skus/{sku_id}/forecast')
def get_forecast(sku_id: str, request: Request):
    with read_connection(request) as conn:
        item = next((x for x in recommendations(conn, [sku_id]) if x['sku_id'] == sku_id), None)
        if item is None:
            raise HTTPException(404, 'Товар не найден')
        history = rows(conn, select(sales_daily.c.date, sales_daily.c.qty, sales_daily.c.price)
                       .where(sales_daily.c.sku_id == sku_id).order_by(sales_daily.c.date))
        forecast = rows(conn, select(forecast_daily.c.date, forecast_daily.c.p10, forecast_daily.c.p50, forecast_daily.c.p90)
                        .where(forecast_daily.c.sku_id == sku_id).order_by(forecast_daily.c.date))
        info = state(conn)
        return {'import_id': info['import_id'], 'sku_id': sku_id, 'sku': item, 'history': history, 'forecast': forecast,
                'model': info['metrics']['selected_model'], 'test_wape': item['test_wape'], 'metrics': info['metrics'],
                'source': info['source']}


@router.get('/recommendations')
def list_recommendations(request: Request):
    with read_connection(request) as conn:
        items = recommendations(conn)
        payload = {'items': items, 'summary': summary(items), 'import': state(conn)}
    # Encode only dates in rows; database values otherwise are JSON primitives.
    for item in items:
        for key in ('as_of_date', 'due_date'):
            item[key] = item[key].isoformat()
    return JSONResponse(payload)


@router.post('/orders/export')
def export_orders(body: ExportRequest, request: Request, format: Literal['csv', 'xlsx'] = 'csv'):
    with read_connection(request) as conn:
        if body.import_id is not None and (state(conn) or {}).get('import_id') != body.import_id:
            raise HTTPException(409, 'Данные изменились. Обновите страницу и заново проверьте заказ.')
        selected = list(dict.fromkeys(body.sku_ids))
        items = {x['sku_id']: x for x in recommendations(conn, selected)}
        if any(s not in items for s in selected):
            raise HTTPException(404, 'Один или несколько SKU не найдены')
        if any(items[s]['recommended_qty'] <= 0 for s in selected):
            raise HTTPException(422, 'Выбери только товары с положительным объёмом заказа')
        if format == 'xlsx':
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = 'Orders'
            sheet.append(['sku_id', 'qty', 'supplier_id', 'due_date'])
            for s in selected:
                x = items[s]
                sheet.append([s, x['recommended_qty'], x['supplier_id'], x['due_date']])
                for col in (1, 3):
                    sheet.cell(sheet.max_row, col).data_type = 's'
                sheet.cell(sheet.max_row, 4).number_format = 'yyyy-mm-dd'
            sheet.freeze_panes = 'A2'
            sheet.auto_filter.ref = sheet.dimensions
            for col, width in zip('ABCD', (28, 12, 24, 16)):
                sheet.column_dimensions[col].width = width
            buffer = io.BytesIO()
            workbook.save(buffer)
            workbook.close()
            return Response(buffer.getvalue(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                            headers={'Content-Disposition': 'attachment; filename="stocksight_order.xlsx"'})
        out = io.StringIO(newline='')
        writer = csv.writer(out)
        writer.writerow(['sku_id', 'qty', 'supplier_id', 'due_date'])
        def safe_cell(value):
            # Neutralize spreadsheet formulas in user-supplied identifiers.
            return "'" + value if value.startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else value
        for s in selected:
            x = items[s]
            writer.writerow([safe_cell(s), x['recommended_qty'], safe_cell(x['supplier_id']), x['due_date'].isoformat()])
        return Response(out.getvalue().encode('utf-8-sig'), media_type='text/csv',
                        headers={'Content-Disposition': 'attachment; filename="stocksight_order.csv"'})
