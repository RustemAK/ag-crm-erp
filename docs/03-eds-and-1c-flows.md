# 3. Процессы ЭЦП РК, согласования и интеграции с 1С

---

## 3.1. Жизненный цикл документа (State Machine)

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Создание из шаблона или загрузка PDF
    DRAFT --> IN_APPROVAL: Отправка на согласование
    IN_APPROVAL --> CHANGES_REQUESTED: Отклонено (с комментарием)
    CHANGES_REQUESTED --> IN_APPROVAL: Загрузка новой версии (v+1)
    IN_APPROVAL --> APPROVED_FOR_SIGN: Все шаги согласования пройдены
    APPROVED_FOR_SIGN --> PARTIALLY_SIGNED: Подписала 1-я сторона (напр. Директор)
    PARTIALLY_SIGNED --> SIGNED: Подписали все требуемые стороны
    APPROVED_FOR_SIGN --> SIGNED: Односторонний документ (напр. приказ)
    SIGNED --> EXPIRED: Истек valid_until (для договоров)
    IN_APPROVAL --> REJECTED: Полный отказ
    DRAFT --> CANCELLED: Отмена
```

---

## 3.2. Подписание с ПК сотрудника офиса (NCALayer + NCANode)

Подписание выполняется из веб-интерфейса (Next.js) авторизованным сотрудником (например, Директором) через локально запущенный **NCALayer** (`wss://127.0.0.1:13579/`).

```mermaid
sequenceDiagram
    actor Director as Директор (Браузер)
    participant NCALayer as NCALayer (localhost:13579)
    participant API as FastAPI Backend
    participant MinIO as MinIO S3
    participant NCANode as NCANode (Docker)
    participant NUC as НУЦ РК (OCSP/TSP)

    Director->>API: GET /api/v1/documents/{id}/sign-payload
    API->>MinIO: Получить PDF текущей версии (sha256)
    API-->>Director: Base64 PDF (или хэш) + signing_session_id

    Director->>NCALayer: WebSocket: createCMSSignatureFromBase64 (с меткой TSP)
    NCALayer-->>Director: Запрос пароля к ЭЦП -> возврат CMS (Base64)

    Director->>API: POST /api/v1/eds/ncalayer/verify {session_id, cms_base64}
    API->>NCANode: POST /cms/verify (cms + исходный PDF, checkOCSP=true, checkTSP=true)
    NCANode->>NUC: Проверка OCSP/CRL и TSP
    NUC-->>NCANode: Статус сертификата GOOD + timestamp
    NCANode-->>API: JSON: valid=true, subject(CN, IIN, BIN), serial, tsp

    API->>API: Сверка IIN/BIN сертификата с user.iin / БИН ТОО AG DISINFECTION SERVICES
    API->>MinIO: Сохранить .cms в signatures/
    API->>API: Наложить визуальный штамп ЭЦП + QR /verify/{hash} (pypdf + qrcode)
    API->>MinIO: Сохранить stamped_pdf в documents/
    API->>API: Обновить статус документа, записать eds_signatures и audit_logs
    API-->>Director: 200 OK (документ подписан, ссылка на PDF со штампом)
```

---

## 3.3. Подписание со смартфона по QR / одноразовой ссылке (eGov Mobile / Business)

Используется для:
1. **Внешних контрагентов** (договоры, допсоглашения, АВР);
2. **Выездных дезинфекторов** (кадровые приказы, накладные на выдачу химии/оборудования) без создания учетных записей в CRM.

```mermaid
sequenceDiagram
    actor Manager as Менеджер / HR / Кладовщик
    participant API as FastAPI Backend
    participant SIGEX as SIGEX eGov API
    actor Signer as Контрагент / Рабочий (Смартфон)
    participant eGov as eGov Mobile / Business
    participant NCANode as NCANode

    Manager->>API: POST /api/v1/documents/{id}/external-sign-link
    API->>API: Создать signing_session (token_hash, expected_bin_iin, TTL 24-72ч)
    API-->>Manager: Одноразовая ссылка https://crm.ag.kz/sign/{token} + QR

    Manager->>Signer: Отправка ссылки/QR (WhatsApp/Email/экран склада)
    Signer->>API: GET /api/v1/public/sign/{token} (+ ввод 4 цифр БИН/ИИН или PIN)
    API->>SIGEX: Зарегистрировать документ/сессию для eGov QR-подписания
    SIGEX-->>API: eGov Mobile deep-link / QR payload + sigex_doc_id
    API-->>Signer: Страница просмотра PDF + кнопка «Подписать в eGov Mobile» + QR

    Signer->>eGov: Подтверждает подписание личной/юр. ЭЦП
    eGov->>SIGEX: Передача сформированной CMS-подписи

    loop Polling / Webhook (Taskiq worker или frontend polling каждые 3 сек)
        API->>SIGEX: Проверка статуса подписания по sigex_doc_id
    end

    SIGEX-->>API: Получена CMS-подпись
    API->>NCANode: POST /cms/verify (проверка подписи, OCSP, TSP)
    NCANode-->>API: valid=true, cert_iin, cert_bin

    alt cert_bin или cert_iin != expected_bin_iin
        API->>API: Отклонить подпись + Audit Log (BIN/IIN mismatch)
        API-->>Signer: Ошибка: документ должен быть подписан ЭЦП с БИН/ИИН {expected}
    else Совпадает
        API->>API: Сохранить .cms, пересобрать PDF со штампом обеих сторон + QR
        API->>API: Закрыть signing_session (SIGNED), уведомить менеджера в Telegram
        API-->>Signer: Успех + кнопка скачать подписанный PDF
    end
```

### Fallback-сценарий для выездных рабочих без ЭЦП
Если у конкретного рабочего отсутствует ЭЦП в eGov Mobile:
1. Кладовщик или HR распечатывает накладную/приказ из CRM (на форме уже есть номер и штрихкод).
2. Рабочий подписывает бумажный экземпляр.
3. Офисный сотрудник переводит сессию в статус `PAPER_SCAN_FALLBACK` и загружает фото/скан в архив. В `audit_logs` фиксируется, кто загрузил скан вместо ЭЦП.

---

## 3.4. Архитектура интеграции с 1С:Бухгалтерия для Казахстана (8.3)

### Сетевой контур (без открытия портов офиса)
1С в офисе заказчика выступает **инициатором обмена** (через расширение `.cfe` с регламентным заданием каждые 15 минут) либо используется **WireGuard VPN-туннель** между сервером 1С и VPS в РК.
* Входящие запросы от 1С идут на `/api/v1/integrations/1c/*` по HTTPS с авторизацией по `X-1C-API-Key` (или mTLS-сертификату).
* Все операции идемпотентны: привязка ведется через таблицу `external_mappings` (`local_id` ↔ `1C Ref_Key UUID`).

### Карта обмена данными

| Поток | Направление | Триггер / Частота | Механика и разрешение конфликтов |
| --- | --- | --- | --- |
| **Контрагенты и договоры** | `1С ↔ CRM` | Раз в 15 мин | Источник истины по БИН и банковским реквизитам — 1С. При создании нового клиента в CRM ставится в очередь выгрузки; в 1С проверяется дубль по БИН. |
| **Счета на оплату** | `CRM → 1С` | По событию / 15 мин | При выставлении счета в CRM передается черновик документа «Счет на оплату покупателю». Бухгалтер проводит его в 1С. |
| **Статусы оплат** | `1С → CRM` | Раз в 15–30 мин | 1С отправляет проведенные платежные поручения/выписки; FastAPI обновляет `payments` и пересчитывает `invoices.payment_status` (`PAID`/`PARTIALLY_PAID`/`OVERDUE`). |
| **Подписанные АВР** | `CRM → 1С` | По факту `SIGNED` | После двустороннего подписания ЭЦП в CRM в 1С уходит черновик «Реализация ТМЗ и услуг» со ссылкой на архивную карточку АВР. |
| **Склад (приход и списание)** | `1С ↔ CRM` | Раз в час / смена | Приходные накладные и остатки грузятся из 1С в `warehouse_batches`; акты списания по обработкам уходят в 1С («Требование-накладная» / «Списание ТМЗ»). |
| **Штатный состав** | `1С → CRM` | Раз в сутки | Приемы/увольнения из 1С обновляют статус в `employees` (`ACTIVE` / `DISMISSED`). При увольнении автоматически блокируется связанный `users.is_active = false`. |
