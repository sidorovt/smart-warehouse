from contextlib import asynccontextmanager
from threading import Lock
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
import logging
from .database import make_engine
from .models import metadata
from .api.routes import router


def create_app(engine=None):
    @asynccontextmanager
    async def lifespan(app):
        db = engine if engine is not None else make_engine()
        try:
            metadata.create_all(db)
            app.state.engine = db
            app.state.import_lock = Lock()
            yield
        finally:
            if engine is None:
                db.dispose()

    app = FastAPI(title='StockSight API', description='Система управления складскими запасами',
                  version='0.2.0', lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
                       allow_methods=['*'], allow_headers=['*'], expose_headers=['Content-Disposition'])

    @app.get('/')
    def root():
        return {'name': 'StockSight', 'version': '0.2.0', 'status': 'running'}

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        logging.getLogger(__name__).error('Database operation failed: %s', type(exc).__name__)
        return JSONResponse(status_code=503, content={'detail': 'Ошибка базы данных'})

    app.include_router(router)
    return app


app = create_app()
