FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 stocksight
COPY backend/requirements.txt /app/backend/requirements.txt
RUN python -m pip install -r /app/backend/requirements.txt
COPY --chown=stocksight:stocksight backend/ /app/backend/
COPY --chown=stocksight:stocksight scripts/prepare_m5.py scripts/benchmark_m5.py /app/scripts/
COPY --chown=stocksight:stocksight data/sales.csv data/stock.csv /app/data/
USER stocksight
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
