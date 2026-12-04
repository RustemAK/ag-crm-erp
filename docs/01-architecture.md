# 1. Архитектура системы CRM/ERP для ТОО «AG DISINFECTION SERVICES»

> **Утвержденный стек:**
> - **Frontend:** Next.js (App Router, React, TypeScript, Tailwind CSS)
> - **Backend:** **Python 3.12 + FastAPI** (SQLAlchemy 2.0 async + Alembic + Pydantic v2 + Taskiq/ARQ + WeasyPrint + aiogram)
> - **Database & Queue:** PostgreSQL 16 + Redis 7
> - **Storage:** MinIO (S3-совместимое объектное хранилище)
> - **Crypto:** NCANode (Docker) + NCALayer (ПК) + SIGEX eGov API (QR / eGov Mobile & Business)
> - **Хостинг:** Облачный VPS на территории РК (4 vCPU, 8–12 GB RAM, 120+ GB NVMe, статический IPv4, Ubuntu 24.04 LTS)

---

## 1.1. Контейнерная архитектура (Deployment & Network Topology)

```mermaid
flowchart TB
    subgraph External["Внешний мир"]
        OfficePC["ПК сотрудников офиса\n(Браузер + NCALayer 127.0.0.1:13579)"]
        SignerPhone["Смартфон контрагента / рабочего\n(eGov Mobile / eGov Business)"]
        SIGEX["SIGEX API\n(eGov Mobile QR / подпись)"]
        NUC["НУЦ РК\n(OCSP / CRL / TSP)"]
        TG["Telegram Bot API"]
        OneC["1С:Бухгалтерия 8.3 (Офис РК)\nРасширение .cfe / OData"]
        BackupS3["Внешний S3-бакет в другом ДЦ РК\n(ночные бэкапы, retention 30+ дн.)"]
    end

    subgraph VPS["Облачный VPS в РК (Docker Compose)"]
        Nginx["Nginx Reverse Proxy\nTLS 1.2/1.3 (Let's Encrypt) + Rate Limit"]
        Frontend["Next.js Frontend\n(SSR/SPA, Tailwind CSS, i18n RU/KZ)"]
        Backend["FastAPI Backend API\n(REST + RBAC + WeasyPrint PDF)"]
        Worker["Python Worker + Scheduler\n(Taskiq/ARQ + aiogram Telegram Bot)"]
        Postgres[("PostgreSQL 16\nТранзакционные данные + Audit Log")]
        Redis[("Redis 7\nОчереди, кэш, сессии, rate-limit")]
        MinIO[("MinIO S3\nPDF, CMS/XML подписи, сканы, СГР")]
        NCANode["NCANode Container (Java)\nВалидация ЭЦП, OCSP/CRL, TSP"]
    end

    OfficePC -->|HTTPS| Nginx
    OfficePC <-->|WSS localhost| OfficePC
    SignerPhone -->|HTTPS одноразовая ссылка| Nginx
    SignerPhone <-->|QR / AppLink| SIGEX

    Nginx --> Frontend
    Nginx --> Backend

    Frontend -->|REST JSON| Backend
    Backend --> Postgres
    Backend --> Redis
    Backend --> MinIO
    Backend -->|REST| NCANode
    Backend -->|HTTPS REST| SIGEX

    Worker --> Postgres
    Worker --> Redis
    Worker --> MinIO
    Worker -->|HTTPS| TG
    NCANode -->|OCSP/CRL/TSP| NUC

    OneC -->|WireGuard VPN или исходящий HTTPS + API Token/mTLS| Nginx
    Postgres -.->|pg_dump| BackupS3
    MinIO -.->|mc mirror| BackupS3
```

---

## 1.2. Модульная структура FastAPI Backend (`app/modules/*`)

Для команды 1–3 разработчиков и нагрузки 10–15 офисных пользователей + внешние подписанты выбран **модульный монолит** на FastAPI. Каждый бизнес-домен изолирован в своем пакете (`router.py`, `schemas.py`, `models.py`, `service.py`, `repository.py`):

| Модуль (`app/modules/`) | Релиз | Зона ответственности |
| --- | --- | --- |
| `auth` | Релиз 1 | JWT + Refresh cookies, Argon2id/bcrypt, 30 мин idle timeout, rate-limit входа, M:N роли и permissions |
| `audit` | Релиз 1 | Append-only журнал аудита: `user_id`, `ip`, `user_agent`, `action`, `entity_type`, `entity_id`, `changes_json` |
| `crm` | Релиз 1 | Контрагенты (БИН/ИИН), контакты, объекты ($м^2$, тип, бригада, периодичность), канбан сделок, график обработок |
| `documents` | Релиз 1 | Шаблоны договоров/АВР/приказов, генерация PDF (Jinja2 + WeasyPrint), маршруты согласования, версионность |
| `eds` | Релиз 1 | Интеграция с NCALayer (подготовка/прием CMS/XML), SIGEX QR (eGov Mobile/Business), валидация NCANode, наложение штампа ЭЦП (pypdf + qrcode) |
| `archive` | Релиз 1 | Цифровой архив (договоры, АВР, СГР, лицензии, сертификаты, приказы), фильтры, Soft Delete (только Admin) |
| `billing` *(расш. ТЗ)* | Релиз 1 | Счета на оплату, статусы оплат, учет дебиторки (нужно для заявленной в ТЗ синхронизации с 1С) |
| `tasks` | Релиз 1 | Поручения офисным сотрудникам с дедлайнами и чек-листами, привязка к клиенту/договору/закупке |
| `notifications` | Релиз 1 | Центр уведомлений в UI + Telegram-бот (`aiogram`) + ежедневные триггеры сроков |
| `dashboard` | Релиз 1 | Агрегированные KPI для панели Руководителя (воронка, бюджет, подписи, просрочки, остатки, медкнижки) |
| `warehouse` | Релиз 2 | Номенклатура (химия, СИЗ, оборудование), партии, сроки годности (60/30 дн.), выдача бригадам, списание, заявки на закуп |
| `hr` | Релиз 2 | Штат (офис + выездные без логина), бригады, медкнижки/медосмотры/ТБ, отпуска, кадровые приказы на ЭЦП |
| `sync_1c` | После Р1 | Адаптер обмена с 1С 8.3 (REST-эндпоинты для `.cfe` расширения / OData-поллер), `external_mappings`, `sync_logs` |

---

## 1.3. Почему связка FastAPI + WeasyPrint + Taskiq оптимальна для VPS

1. **Экономия ~1 GB RAM на PDF-генерации:**
   Вместо запуска тяжелого headless-браузера (Chromium/Puppeteer), который потребляет 0.5–1.5 GB RAM, используется связка **Jinja2 (HTML/CSS) → WeasyPrint → pypdf + reportlab/qrcode** для вставки векторного штампа ЭЦП и QR-кода проверки. Это позволяет комфортно уместить всё (включая Java-контейнер `NCANode`) на VPS 4 vCPU / 8–12 GB RAM.
2. **Асинхронность и фоновые задачи без блокировки API:**
   - Входящие запросы от пользователей обслуживает `uvicorn` / `gunicorn` (FastAPI async + `asyncpg`).
   - Тяжелые операции (генерация PDF, запросы к `NCANode` / `SIGEX`, массовый импорт Excel из 1С, рассылка в Telegram, крон-проверки сроков) вынесены в отдельный контейнер `worker` на `Taskiq` + `Redis`.
3. **Удобный импорт и работа с 1С:**
   `openpyxl` / `lxml` / `httpx` позволяют быстро реализовать как первичную миграцию справочников из Excel/XML на этапе пилота (Неделя 6), так и регулярную двустороннюю синхронизацию с 1С 8.3.

---

## 1.4. Ключевые доработки сверх исходного текста ТЗ

В процессе проектирования заложены решения для пробелов, выявленных при аудите ТЗ:
1. **Множественные роли (M:N):** таблица `user_roles` вместо жесткой привязки одной роли к пользователю (для 10–15 сотрудников неизбежно совмещение должностей).
2. **Проверка БИН/ИИН подписанта в ЭЦП:** бэкенд сверяет `BIN`/`IIN` из сертификата (ответ NCANode) с реквизитами контрагента или сотрудника в БД.
3. **Защита внешних одноразовых ссылок подписания:** TTL (24–72 ч.), одноразовость после подписания, опциональный PIN-код / проверка последних 4 цифр БИН/ИИН перед открытием коммерческого PDF.
4. **Модуль счетов и оплат (`invoices`, `payments`):** закрывает разрыв между CRM и таблицей обмена 1С (раздел 8.1 ТЗ).
5. **Фасовка и нормы расхода химии:** хранение остатков в базовых единицах (`мл`, `г`, `шт`) с коэффициентом тары (`канистра = 5000 мл`) + справочник норм расхода по типам обработки для корректного списания.
6. **Fallback для выездных рабочих без ЭЦП:** возможность загрузить скан подписанной вручную накладной/приказа, если у конкретного дезинфектора отсутствует личная ЭЦП в eGov Mobile.

---

## 1.5. Нефункциональные требования и безопасность

* **Аутентификация:** пароли хэшируются через `Argon2id` (`pwdlib`/`passlib`). Короткий `access_token` (15 мин) + `refresh_token` в `HttpOnly; Secure; SameSite=Lax` cookie. При отсутствии активности > 30 мин (`last_activity_at` в Redis) сессия закрывается автоматически.
* **Rate Limiting:** через Nginx + Redis (лимит на `/api/v1/auth/login` — 5 попыток за 15 мин; лимит на публичные `/api/v1/sign/*` и `/api/v1/verify/*`).
* **Хранение файлов (MinIO):** бакеты разделены по назначению (`templates`, `documents`, `signatures`, `archive-scans`, `backups`). Прямой публичный доступ к бакетам закрыт — выдача файлов только через авторизованный бэкенд или короткоживущие presigned URL.
* **Резервное копирование:** ежедневный cron в `02:00` (`Asia/Almaty`) делает дамп PostgreSQL (`pg_dump -Fc`) и синхронизацию MinIO во внешний S3-бакет в другом ДЦ РК с глубиной хранения ≥ 30 дней.
