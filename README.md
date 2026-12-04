# CRM/ERP-система с модулем ЭЦП РК для ТОО «AG DISINFECTION SERVICES»

Проектная документация и архитектурный каркас системы на стеке **Next.js (TypeScript) + Python (FastAPI) + PostgreSQL 16 + Redis + MinIO + NCANode + SIGEX**.

## Структура проекта

1. [01-architecture.md](docs/01-architecture.md) — контейнерная и сетевая архитектура, модули FastAPI, обоснование `WeasyPrint` + `Taskiq`, доработки сверх ТЗ и требования безопасности.
2. [02-database-schema.md](docs/02-database-schema.md) и [schema.sql](database/schema.sql) — ER-диаграммы и полный SQL DDL (PostgreSQL 16) для всех модулей, включая неизменяемый `audit_logs`, защиту от удаления подписанных документов и учет фасовки химии.
3. [03-eds-and-1c-flows.md](docs/03-eds-and-1c-flows.md) — жизненный цикл документа, sequence-диаграммы подписания через NCALayer (ПК) и eGov Mobile / SIGEX (QR), проверка БИН/ИИН подписанта и архитектура синхронизации с 1С:Бухгалтерия 8.3.
4. [04-api-and-ui-map.md](docs/04-api-and-ui-map.md) — матрица доступа RBAC (M:N роли), список REST API эндпоинтов `/api/v1/*` и карта экранов бокового меню.
5. [05-roadmap.md](docs/05-roadmap.md) — сопоставление сроков ТЗ с реалистичным графиком (13 недель), критерии приемки этапов и чек-лист запуска в продакшен.
6. [docker-compose.yml](docker-compose.yml) и [.env.example](.env.example) — конфигурация контейнеров с лимитами памяти под VPS 8–12 GB RAM в РК.
