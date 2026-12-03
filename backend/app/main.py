from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


app = FastAPI(
    title="StockSight API",
    description=(
        "API системы интеллектуального управления "
        "складскими запасами"
    ),
    version="0.1.0",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "name": "StockSight",
        "version": "0.1.0",
        "description": "Smart Inventory Management System",
        "status": "running",
    }


@app.get("/api/v1/health")
def health_check():
    return {
        "status": "ok",
        "service": "StockSight Backend",
    }
