# 4. Матрица прав (RBAC), REST API-контракты и карта UI

---

## 4.1. Ролевая матрица доступа (RBAC)

Роли назначаются пользователям по схеме **M:N** (`user_roles`). Итоговые права пользователя — объединение (`UNION`) всех `permissions` его ролей.

| Модуль / Операция | Админ (`ADMIN`) | Директор (`DIRECTOR`) | Менеджер (`MANAGER`) | Бухгалтер / Юрист (`ACCOUNTANT_LAWYER`) | Кладовщик / Снабженец (`WAREHOUSE`) | HR (`HR`) | Внешний подписант (без логина) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Пользователи, роли, справочники, 1С-логи** | Full | Read | — | — | — | — | — |
| **Журнал аудита (`audit_logs`)** | Read | Read | — | — | — | — | — |
| **Дашборд руководителя** | Full | Full | — | Read (фин/док) | — | — | — |
| **Контрагенты и объекты обработки** | Full | Read | Full | Read / Edit реквизиты | — | — | — |
| **Сделки (канбан) и график обработок** | Full | Read | Full | Read | — | — | — |
| **Черновики договоров / АВР / счетов** | Full | Read | Create / Edit | Review / Edit | — | — | — |
| **Согласование договоров / АВР** | Full | Approve / Reject | Submit | Approve / Reject | — | — | — |
| **Подписание ЭЦП (внутреннее NCALayer)** | Full | Sign | — | — | — | — | — |
| **Выпуск QR/ссылки для внешнего подписания** | Full | Full | Create | Create | Create (накл.) | Create (приказ) | — |
| **Подписание по одноразовой ссылке / QR** | — | — | — | — | — | — | Sign (свой док) |
| **Цифровой архив (просмотр/скачивание)** | Full | Read | Read (CRM-доки) | Full | Read (СГР/накл.) | Read (HR-доки) | — |
| **Мягкое удаление из архива (`Soft Delete`)** | **Only Admin** | — | — | — | — | — | — |
| **Задачи и поручения** | Full | Create / Full | Create / Own | Create / Own | Create / Own | Create / Own | — |
| **Склад (партии, выдача, списание)** | Full | Read | Read (остатки) | Read | Full | — | — |
| **Заявки на закуп (создание / согласование)** | Full | Approve / Reject | — | Approve / Reject | Create / Track | — | — |
| **Кадры, бригады, медкнижки, приказы** | Full | Sign приказы | Read (бригады) | Read | Read (бригады) | Full | — |

---

## 4.2. Основные эндпоинты REST API (`/api/v1`)

FastAPI автоматически генерирует OpenAPI 3.1 (`/api/docs`, в продакшене закрыт или только для `ADMIN`).

### `auth` и `users`
* `POST /api/v1/auth/login` — вход (проверка rate-limit, выдача `access_token` + `HttpOnly refresh_token`)
* `POST /api/v1/auth/refresh` — продление токена + обновление `last_activity_at` (ошибка `401` если простой > 30 мин)
* `POST /api/v1/auth/logout` — отзыв сессии
* `GET /api/v1/auth/me` — профиль текущего пользователя, список ролей и permissions, статус привязки Telegram
* `POST /api/v1/auth/telegram-link` — генерация deep-link кода для привязки Telegram-бота
* `GET/POST/PATCH /api/v1/users` — управление пользователями и назначение ролей (`ADMIN`)

### `crm` (Клиенты, объекты, сделки, график обработок)
* `GET/POST /api/v1/counterparties`, `GET/PATCH /api/v1/counterparties/{id}`
* `POST /api/v1/counterparties/import-excel` — импорт базы из 1С/Excel (валидация БИН, превью дублей)
* `GET/POST/PATCH /api/v1/objects` — объекты обработки (привязка к контрагенту и бригаде)
* `GET/POST/PATCH /api/v1/deals`, `POST /api/v1/deals/{id}/move-stage` — канбан и история переходов
* `GET/POST/PATCH /api/v1/treatments/schedule` — календарь плановых/выполненных обработок, отметка выполнения (с триггером списания химии в Р2)

### `documents`, `eds` и `archive`
* `GET/POST /api/v1/documents` — создание из шаблона (рендер Jinja2 → WeasyPrint PDF) или загрузка файла (СГР, лицензия, скан)
* `POST /api/v1/documents/{id}/versions` — загрузка/генерация новой версии при доработке
* `POST /api/v1/documents/{id}/submit-approval` — запуск маршрута согласования (`approval_steps`)
* `POST /api/v1/documents/{id}/approve` / `request-changes` — согласование или возврат с комментарием
* `GET /api/v1/documents/{id}/sign-payload` — получение PDF в Base64 и создание сессии `NCALAYER`
* `POST /api/v1/eds/ncalayer/verify` — проверка CMS-подписи в `NCANode` (OCSP+TSP), сверка ИИН/БИН, наложение штампа ЭЦП
* `POST /api/v1/documents/{id}/external-sign-link` — выпуск одноразовой ссылки + QR (`SIGEX`)
* `GET /api/v1/archive` — поиск по архиву (фильтры: тип, контрагент, БИН, номер, статус, период, `valid_until`)
* `DELETE /api/v1/archive/{id}` — только **Soft Delete** и только `ADMIN` (с обязательным указанием причины в `audit_logs`)

### `public` (без авторизации, защищено токеном/хэшем и rate-limit)
* `GET /api/v1/public/sign/{token}` — получение информации и инициирование QR/AppLink в SIGEX (при включенном PIN — запрос последних 4 цифр БИН/ИИН)
* `GET /api/v1/public/sign/{token}/status` — polling статуса подписания из SIGEX + завершение в NCANode
* `GET /api/v1/public/verify/{verify_hash}` — публичная страница проверки подлинности по QR на штампе PDF (кто, когда, статус ОЦСП, хэш файла)

### `billing` *(расширение ТЗ)*, `tasks`, `dashboard`, `audit`
* `GET/POST /api/v1/invoices`, `GET /api/v1/invoices/{id}`, `POST /api/v1/invoices/{id}/payments`
* `GET/POST/PATCH /api/v1/tasks`, `POST /api/v1/tasks/{id}/checklist`
* `GET /api/v1/dashboard/executive` — агрегация: воронка, бюджет в работе, документы на подпись, просроченные задачи, истекающие договоры (30/14 дн.), критические остатки, истекающие медкнижки
* `GET /api/v1/audit-logs` — журнал аудита с фильтрацией (`ADMIN`, `DIRECTOR`)

### `warehouse` и `hr` (Релиз 2)
* `GET/POST/PATCH /api/v1/warehouse/nomenclature` — номенклатура, единицы, тара, нормы расхода, мин. остаток
* `GET/POST /api/v1/warehouse/batches` — партии прихода со сроками годности (цветовая индикация ≤ 60 / ≤ 30 дн.)
* `POST /api/v1/warehouse/movements/issue` — выдача химии/СИЗ/оборудования бригаде (с генерацией накладной и QR-ссылки)
* `POST /api/v1/warehouse/movements/write-off` — списание по выполненной обработке (FEFO по партиям) или по истечению срока
* `GET/POST /api/v1/purchase-requests`, `POST /api/v1/purchase-requests/{id}/approve`
* `GET/POST/PATCH /api/v1/hr/employees` — штат (офис + выездные без логина)
* `GET/POST/PATCH /api/v1/hr/brigades` — состав бригад и старшие дезинфекторы
* `GET/POST/PATCH /api/v1/hr/medical-records` — медкнижки, медосмотры, допуски ТБ
* `GET/POST /api/v1/hr/leaves` — отпуска/больничные/командировки + генерация приказа на ЭЦП

### `integrations/1c` (после Релиза 1)
* `POST /api/v1/integrations/1c/counterparties/sync`
* `POST /api/v1/integrations/1c/payments/sync`
* `GET /api/v1/integrations/1c/documents/export` (счета и подписанные АВР для проведения в 1С)
* `POST /api/v1/integrations/1c/stock/sync`
* `POST /api/v1/integrations/1c/employees/sync`

---

## 4.3. Карта интерфейса (All-in-One Sidebar в Next.js)

```text
├── Дашборд (Руководитель / Моя сводка)
├── CRM
│   ├── Воронка сделок (Канбан)
│   ├── Контрагенты
│   ├── Объекты обработки
│   └── График обработок (Календарь)
├── Документы и ЭЦП
│   ├── На согласовании и подписи
│   ├── Договоры и доп. соглашения
│   ├── Акты выполненных работ (АВР)
│   ├── Счета на оплату и оплаты
│   └── Шаблоны документов
├── Цифровой архив
│   └── Реестр (Договоры, АВР, СГР, Лицензии, Приказы)
├── Задачи
├── Склад и закупки (Релиз 2)
│   ├── Остатки и партии (светофор сроков 60/30 дн.)
│   ├── Движение ТМЦ и выдача бригадам
│   ├── Заявки на закуп
│   └── Справочник номенклатуры
├── Кадры / HR (Релиз 2)
│   ├── Сотрудники (Офис / Выездные)
│   ├── Бригады
│   ├── Медкнижки и допуски (светофор сроков)
│   └── Отпуска и приказы ЭЦП
└── Администрирование
    ├── Пользователи и роли
    ├── Журнал аудита
    ├── Синхронизация с 1С и логи
    └── Настройки (Telegram, i18n RU/KZ)
```
