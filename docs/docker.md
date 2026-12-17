# StockSight: запуск через Docker Compose

Для защиты на подготовленном ноутбуке используйте [отдельную инструкцию](demo-check.md). Команды ниже переключат группу stocksight на обычную базу и порт 8080.

Требуется Docker Desktop с Linux containers (WSL 2 на Windows). Запуск из корня репозитория. Существующий локальный `.env` не меняется. База контейнера независима от локальной PostgreSQL; порт 5432 не публикуется. Интерфейс доступен только на loopback (127.0.0.1:8080). Не предназначено для публичного развёртывания без авторизации.

## Первый запуск (PowerShell)

Убедитесь, что в репозитории есть `backend/requirements.txt`, `frontend/package-lock.json`, `data/sales.csv` и `data/stock.csv`. При отсутствии lock-файла выполните `npm install` в `frontend`; при отсутствии демоданных запустите `python scripts/generate_demo_data.py` в локальном Python.

Создайте пароль **один раз**, не перезаписывайте его при следующих запусках:

```powershell
if (-not (Test-Path .env.docker)) {
    "STOCKSIGHT_DOCKER_PASSWORD=$([guid]::NewGuid().ToString('N'))$([guid]::NewGuid().ToString('N'))" | Set-Content -Encoding ascii .env.docker
}
git check-ignore .env.docker
docker compose --env-file .env.docker config --quiet
docker compose --env-file .env.docker up -d --build --wait
docker compose --env-file .env.docker ps
```

Откройте http://127.0.0.1:8080/ и импортируйте встроенные демоданные через интерфейс. Swagger: http://127.0.0.1:8080/docs (ресурсы Swagger загружаются из CDN). Health: http://127.0.0.1:8080/api/v1/health.

## Проверки

```powershell
docker compose --env-file .env.docker exec -e STOCKSIGHT_TEST_POSTGRES=1 backend python -m pytest backend/tests -v
```

Тесты API создают отдельную временную схему. Для проверки сквозного сценария импортируйте демо, выберите товар, скачайте заказ, затем попробуйте некорректный CSV. После остановки и повторного запуска данные должны сохраниться.

```powershell
docker compose --env-file .env.docker down
docker compose --env-file .env.docker up -d
```

Команда `down` сохраняет именованный том `pgdata`. Не используйте `down -v`, если не хотите удалить контейнерную БД. Не меняйте пароль в `.env.docker` после первого запуска: PostgreSQL инициализирует пароль только при создании пустого тома.

## Диагностика

```powershell
docker compose --env-file .env.docker logs --tail 100 db backend frontend
```

Nginx проксирует `/api/`, `/docs` и `/openapi.json` в FastAPI. Backend ждёт готовности PostgreSQL по healthcheck. Импорт синхронный; таймаут ожидания ответа 1860 секунд, чтобы не оборвать синхронный импорт до целевых 30 минут. СУБД, API и фронтенд работают в отдельной сети Compose. Для учебного локального MVP пользователь, созданный официальным образом postgres, имеет расширенные права внутри контейнера; для production нужен отдельный ограниченный пользователь приложения. Файл `.env.docker` не коммитить.
