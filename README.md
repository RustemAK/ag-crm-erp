# CRM/ERP-система с модулем ЭЦП РК — ТОО «AG DISINFECTION SERVICES»

Корпоративная CRM/ERP-платформа для управления продажами, санитарными обработками (дезинфекция, дезинсекция, дератизация), договорным документооборотом с подписанием ЭЦП РК, складом препаратов по принципу FEFO, кадрами и интеграцией с 1С.

---

## Основные возможности

- **Дашборд руководителя (`RU` / `KK`)**: бюджет активной воронки, документы на согласовании и подписи, истекающие договоры (`30 / 14` дней), дебиторская задолженность.
- **CRM и операционный учёт**:
  - **Контрагенты** (`ТОО / АО`, `ИП`, `Физлицо`): реквизиты, контактные лица, импорт из Excel (`.xlsx` / `.xlsm`), раздельное право редактирования банковских реквизитов.
  - **Объекты обработки**: адреса, площади, периодичность, виды работ, закрепление выездных бригад.
  - **Канбан сделок**: перетаскивание карточек мышкой (**Drag & Drop**) между этапами воронки, детальная карточка с редактированием, привязкой объектов и историей переходов.
  - **График обработок**: планирование и контроль выполнения работ.
- **Документооборот, Шаблоны и ЭЦП РК**:
  - **Визуальный WYSIWYG-редактор шаблонов** (+ вкладка HTML-кода, вставка Jinja2-переменных, **импорт из Word `.docx`**, live **PDF-предпросмотр**).
  - Генерация векторных PDF на `ReportLab` с поддержкой кириллицы, QR-кодом верификации (`/verify/[hash]`) и штампами ЭЦП.
  - Маршруты согласования, версионирование PDF, подписание через **NCALayer** (`wss://127.0.0.1:13579/`) и выпуск одноразовых ссылок для внешнего подписания (`/sign/[token]` / SIGEX / NCANode).
  - **Счета на оплату** (фиксация частичных/полных оплат) и **Цифровой архив** (мягкое удаление с аудитом только для Администратора).
- **Задачи и чек-листы**: поручения с приоритетами, сроками и интерактивными чек-листами.
- **Склад ТМЦ (FEFO) и закупки**: номенклатура, партии со светофором сроков годности (`60 / 30` дней), выдача бригадам и списание по FEFO, заявки на закуп.
- **Кадры / HR**: сотрудники (офисные и выездные), бригады, медкнижки и допуски со светофором сроков, отпуска и кадровые приказы.
- **Безопасность, RBAC и Аудит**:
  - M:N роли (`ADMIN`, `DIRECTOR`, `MANAGER`, `ACCOUNTANT_LAWYER`, `WAREHOUSE`, `HR`) + **помодульные индивидуальные переопределения прав (`ALLOW` / `DENY`)** на каждого пользователя.
  - Аутентификация через JWT + `HttpOnly` refresh cookie (по умолчанию токен и тайм-аут бездействия `1440` минут = 24 часа, refresh `7` дней; автоматический редирект на `/login` при `401`).
  - Неизменяемый журнал аудита (`audit_logs`), синхронизация с 1С (`/admin/sync-1c`), Telegram-уведомления.

---

## Технологический стек

- **Frontend**: Next.js 15 (App Router, Standalone), React 19, TypeScript, Tailwind CSS, Lucide Icons
- **Backend**: Python 3.12+, FastAPI, SQLAlchemy 2 (Async), Pydantic v2, Alembic
- **База данных и кеш**: PostgreSQL 16 (production) / SQLite `aiosqlite` (dev), Redis 7
- **Хранилище файлов и PDF**: MinIO (S3) / локальное хранилище (dev), ReportLab, pypdf, Jinja2, qrcode
- **Фоновые задачи и интеграции**: Taskiq + Redis, NCANode, SIGEX, Telegram Bot API (`aiogram`)

---

## Структура репозитория

```text
.
├── backend/                # FastAPI API, модули доменов, тесты, миграции Alembic
│   ├── app/
│   │   ├── core/           # Config, DB, RBAC, Security, PDF (ReportLab), DOCX-конвертер, Seed
│   │   └── modules/        # auth, crm, documents, eds, billing, tasks, warehouse, hr, dashboard, audit, sync_1c, notifications
│   ├── alembic/            # Миграции схемы БД
│   └── tests/              # Интеграционные автотесты (pytest)
├── frontend/               # Next.js приложение
│   └── src/
│       ├── app/            # Маршруты App Router (CRM, Документы, Склад, HR, Админка)
│       ├── components/     # AppShell и детальные/редакторские модальные окна
│       └── lib/            # API-клиент, AuthContext, i18n (ru/kk), русские метки
├── database/               # Базовый SQL DDL (schema.sql)
├── docs/                   # Архитектурная и проектная документация
├── infra/                  # Конфигурация Nginx
├── docker-compose.yml      # Стек для production-развёртывания
├── start-local.ps1         # Быстрый локальный запуск собранного стенда (Windows)
├── .env.example            # Шаблон переменных окружения
└── LICENSE                 # Лицензия проекта
```

---

## Локальный запуск (Development)

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Создайте `backend\.env` для локальной SQLite-разработки (при необходимости) или используйте значения по умолчанию из `config.py`. Для заполнения справочников, шаблонов и демо-данных:

```powershell
# Базовый seed (RBAC + администратор + типовые шаблоны документов)
.\.venv\Scripts\python.exe -m app.core.seed

# Или расширенный demo-seed с тестовыми сделками, контрагентами, документами, складом и HR
.\.venv\Scripts\python.exe -m app.core.demo_seed

# Запуск API на http://127.0.0.1:8000
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```

API-документация (в `development`): `http://127.0.0.1:8000/api/docs`

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Для запуска production standalone-сборки на Windows также доступен скрипт `.\start-local.ps1` (после `npm run build` и копирования `.next\static` и `public` в `.next\standalone`).

Веб-интерфейс: `http://localhost:3000` (администратор по умолчанию: `admin@ag-disinfection.kz` / `Admin12345!`).

---

## Запуск в Production (Docker Compose)

```bash
cp .env.example .env
# Заполните обязательные секреты: JWT_SECRET_KEY, POSTGRES_PASSWORD, REDIS_PASSWORD,
# MINIO_ROOT_PASSWORD, ONEC_SYNC_API_KEY, PUBLIC_BASE_URL и др.
docker compose up -d --build
```

Состав сервисов: `nginx`, `frontend`, `backend`, `worker` (Taskiq), `scheduler` (Taskiq), `postgres`, `redis`, `minio`, `ncanode`.

---

## Проверки и тесты

### Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend

```powershell
cd frontend
npx tsc --noEmit
npm run lint
npm run build
```

---

## Документация

- [01-architecture.md](docs/01-architecture.md) — архитектура сервисов и требования безопасности.
- [02-database-schema.md](docs/02-database-schema.md) и [schema.sql](database/schema.sql) — структура БД и аудит.
- [03-eds-and-1c-flows.md](docs/03-eds-and-1c-flows.md) — процессы ЭЦП (NCALayer, eGov Mobile / SIGEX) и синхронизация с 1С.
- [04-api-and-ui-map.md](docs/04-api-and-ui-map.md) — матрица прав RBAC, API и UI-карта.
- [05-roadmap.md](docs/05-roadmap.md) — этапы реализации и чек-лист запуска.

---

## Лицензия

Проект распространяется под проприетарной лицензией ТОО «AG DISINFECTION SERVICES» — подробности в файле [LICENSE](LICENSE).
