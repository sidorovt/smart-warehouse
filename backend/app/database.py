"""PostgreSQL connection configuration; no SQLite fallback in production."""
import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def make_engine():
    load_dotenv(ROOT / '.env')
    password = os.getenv('DB_PASSWORD')
    if not password:
        raise RuntimeError('Set DB_PASSWORD in the project .env file')
    url = URL.create('postgresql+psycopg', username=os.getenv('DB_USER', 'stocksight_app'),
                     password=password, host=os.getenv('DB_HOST', 'localhost'),
                     port=int(os.getenv('DB_PORT', '5432')), database=os.getenv('DB_NAME', 'stocksight'))
    return create_engine(url, pool_pre_ping=True, connect_args={'connect_timeout': 5})
