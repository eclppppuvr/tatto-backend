# tatto-backend

Бэкенд AI Tattoo Studio (эпик TBACK-001). Спецификации — в `coddoc/TBACK-001/`.

## Статус

| Часть | Состояние |
|-------|-----------|
| TB-02 Личный кабинет (INT-1…INT-7) | реализовано: `app/` |
| Фундамент задач: `jobs`, `GET /v1/jobs/{id}`, `WS /v1/ws/jobs/{id}`, Celery (очереди `cpu`/`gpu`), S3, `AIEngine` | реализовано, движок пока `stub` |
| TB-03 Extract: `POST /v1/sketches/extract`, `GET /v1/sketches/{id}`, обработчик + OpenCV-движок, MongoDB, история в кабинете | реализовано |
| TB-04 Generation, TB-05 Try-On | не начато (`/v1/generation`, `/v1/tryon`, движки `yandex` и `sd`) |

## Запуск

```bash
cp .env.example .env            # заполнить JWT_SECRET
docker compose up --build       # PostgreSQL + API на :8000, миграции применяются при старте
```

Документация API: http://localhost:8000/docs
Для API-тестов нужны `python-multipart` и остальное из requirements. S3 (dev): http://localhost:9090, bucket `tattoo` создаётся при старте. Ключи для s3mock не проверяются.

Воркер запускается отдельным контейнером `worker-cpu`. Локально без Docker:
`celery -A app.worker.main:celery worker -Q cpu -l info`.

## Разработка и тесты

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest                 # или: python -m unittest discover -s tests -t .
```

Без БД работают тесты бизнес-логики (`tests/test_*service.py`, `test_security.py`, `test_rate_limit.py`);
`tests/test_api.py` использует SQLite in-memory.

## Структура

- `app/domain` — сущности, порты (интерфейсы хранилищ), ошибки
- `app/services` — бизнес-логика (без FastAPI и ORM)
- `app/db` — модели и репозитории SQLAlchemy
- `app/api` — HTTP-слой (REST и WebSocket)
- `app/worker` — Celery: приложение, диспетчер, реестр обработчиков (`handlers.py`), точка входа воркера
- `app/ai` — интерфейс `AIEngine`, `stub`, реестр по `AI_ENGINE`
- `app/storage.py` — S3-совместимое хранилище (ключи иммутабельны, presigned URL по `S3_PUBLIC_URL`)
- `app/db/mongo.py` — эскизы в MongoDB
- `migrations/` — Alembic: users, profiles, refresh_tokens, jobs

## Как добавить обработчик задачи

1. Реализовать функцию `handler(ctx: JobContext) -> output_ref` (прогресс — `ctx.report(0..99)`).
   Временный сбой — `raise TransientJobError()` (повтор через 10/30/90 с, максимум 3 раза);
   окончательный отказ — `raise JobFailure(message, code)`.
2. Зарегистрировать её в `app/worker/handlers.py` по `JobType`.
3. В API создать задачу через `JobService.submit(...)`: он коммитит транзакцию и только потом ставит задачу в очередь.

## Пример: извлечение эскиза

```powershell
$r = Invoke-RestMethod -Method Post -Uri http://localhost:8000/v1/auth/login -ContentType 'application/json' `
  -Body '{"email":"me@example.com","password":"securePass123"}'
$h = @{ Authorization = "Bearer $($r.access_token)" }

# curl.exe, а не алиас curl из PowerShell
curl.exe -X POST http://localhost:8000/v1/sketches/extract -H "Authorization: Bearer $($r.access_token)" `
  -F "file=@photo.jpg" -F "title=Мой эскиз"          # -> {"job_id": "...", "status": "pending"}
Invoke-RestMethod -Uri http://localhost:8000/v1/jobs/<job_id> -Headers $h   # статус и output_ref = id эскиза
Invoke-RestMethod -Uri http://localhost:8000/v1/sketches/<sketch_id> -Headers $h

# История эскизов текущего пользователя (пагинация: page и limit)
Invoke-RestMethod -Uri 'http://localhost:8000/v1/users/me/sketches?page=1&limit=20' -Headers $h

# /v1/jobs/ и /v1/sketches/ без идентификатора не являются collection-маршрутами.
# Для задачи используйте /v1/jobs/<job_id>, для списка эскизов — /v1/users/me/sketches.
```
