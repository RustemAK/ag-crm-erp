# 2. Проектирование базы данных (PostgreSQL 16)

Полный SQL-скрипт DDL находится в файле [schema.sql](file:///c:/Users/user/Documents/Git/CRM/database/schema.sql).

---

## 2.1. ER-диаграмма: Ядро, CRM, Документы и ЭЦП (Релиз 1)

```mermaid
erDiagram
    users ||--o{ user_roles : has
    roles ||--o{ user_roles : grants
    roles ||--o{ role_permissions : includes
    permissions ||--o{ role_permissions : maps

    counterparties ||--o{ counterparty_contacts : has
    counterparties ||--o{ treatment_objects : owns
    counterparties ||--o{ deals : initiates
    deals }o--o{ treatment_objects : "deal_objects"
    deals ||--o{ deal_stage_history : tracks

    counterparties ||--o{ documents : linked_to
    deals ||--o{ documents : linked_to
    document_templates ||--o{ documents : generates
    documents ||--o{ document_versions : versions
    documents ||--o{ approval_steps : routes
    documents ||--o{ signing_sessions : initiates
    documents ||--o{ eds_signatures : signed_by

    counterparties ||--o{ invoices : billed_to
    deals ||--o{ invoices : for_deal
    invoices ||--o{ payments : paid_by
    users ||--o{ tasks : assigned_to
```

---

## 2.2. ER-диаграмма: Склад, Закупки, Кадры и 1С (Релиз 2)

```mermaid
erDiagram
    users ||--o| employees : "optional office link"
    employees ||--o{ brigade_members : joins
    brigades ||--o{ brigade_members : contains
    brigades ||--o{ treatment_objects : assigned_to
    brigades ||--o{ treatment_schedules : executes

    employees ||--o{ employee_medical_records : holds
    employees ||--o{ employee_leaves : takes

    nomenclature ||--o{ warehouse_batches : stocked_in
    nomenclature ||--o{ stock_movements : moved_via
    warehouse_batches ||--o{ stock_movements : deducted_from
    treatment_schedules ||--o{ stock_movements : consumes
    brigades ||--o{ stock_movements : receives

    purchase_requests ||--o{ purchase_request_items : contains
    nomenclature ||--o{ purchase_request_items : requested_in
```

---

## 2.3. Ключевые таблицы и проектные правила

### Безопасность и аудит
* **`audit_logs`** — защищена триггером `trg_audit_logs_immutable`: любые `UPDATE` и `DELETE` запрещены на уровне PostgreSQL.
* **`users` + `user_roles`** — поддерживает множественные роли для одного офисного сотрудника (например, `MANAGER` + `HR`).
* **`documents`** — защищена триггером `trg_documents_no_hard_delete`: если по документу существует запись в `eds_signatures`, физический `DELETE` невозможен; доступно только мягкое удаление (`deleted_at`, `deleted_by`) исключительно с правом `archive.soft_delete` (Администратор).

### ЭЦП и версионность
* **`document_versions`** — при отклонении документа на согласовании и загрузке правки создается `version_number + 1`. Все подписи (`eds_signatures`) и сессии подписания (`signing_sessions`) привязываются к конкретной `version_id` и фиксируют `sha256_hash` файла.
* **`signing_sessions`** — хранит `expected_bin_iin`, что гарантирует проверку соответствия ЭЦП контрагента или рабочего, а также `token_hash` (в БД хранится SHA-256 от токена одноразовой ссылки, а не открытый токен) и `expires_at`.

### Склад, фасовка и сроки годности
* **`nomenclature`** — учет ведется в базовых единицах (`base_unit`: `мл`, `г`, `шт`) с коэффициентом пересчета из тары (`pack_to_base_ratio`). Это решает проблему расхождений, когда канистра 5 л приходит по 1 шт, а на обработку уходит 150 мл.
* **`warehouse_batches`** — партионный учет с индексом `idx_batches_expiry` по `expiry_date` для ежедневного поиска партий со сроком годности ≤ 60 и ≤ 30 дней и списания по принципу **FEFO** (First Expired, First Out).

### Счета и 1С-интеграция
* **`invoices` и `payments`** — закрывают пробел ТЗ между CRM и разделом 8.1 («статусы оплат из 1С»).
* **`external_mappings`** — таблица соответствия локальных `UUID` и `Ref_Key` (GUID) из 1С 8.3, позволяющая безболезненно менять номера документов или наименования без потери связи.
