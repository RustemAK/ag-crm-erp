-- ============================================================================
-- PostgreSQL 16 DDL: Внутренняя CRM/ERP система с модулем ЭЦП РК
-- Заказчик: ТОО «AG DISINFECTION SERVICES»
-- Принципы: UUID PK, TIMESTAMPTZ (UTC), Soft Delete (deleted_at), Audit Log
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ----------------------------------------------------------------------------
-- Общая функция обновления updated_at
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- 1. AUTH, RBAC (M:N), SESSIONS, AUDIT LOG, NOTIFICATIONS
-- ============================================================================

CREATE TABLE roles (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code            VARCHAR(50) NOT NULL UNIQUE, -- ADMIN, DIRECTOR, MANAGER, ACCOUNTANT_LAWYER, WAREHOUSE, HR
    name_ru         VARCHAR(150) NOT NULL,
    name_kk         VARCHAR(150) NOT NULL,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE permissions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code            VARCHAR(100) NOT NULL UNIQUE, -- e.g. 'crm.deals.write', 'archive.soft_delete'
    module          VARCHAR(50) NOT NULL,
    description     TEXT
);

CREATE TABLE role_permissions (
    role_id         UUID NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id   UUID NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email               VARCHAR(255) NOT NULL,
    password_hash       TEXT NOT NULL,
    full_name           VARCHAR(255) NOT NULL,
    iin                 CHAR(12), -- для сверки при подписании ЭЦП с ПК
    phone               VARCHAR(32),
    telegram_chat_id    BIGINT,
    telegram_username   VARCHAR(100),
    preferred_lang      VARCHAR(5) NOT NULL DEFAULT 'ru' CHECK (preferred_lang IN ('ru', 'kk')),
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_count  SMALLINT NOT NULL DEFAULT 0,
    locked_until        TIMESTAMPTZ,
    last_login_at       TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_users_email_active ON users (LOWER(email)) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX uq_users_iin_active ON users (iin) WHERE iin IS NOT NULL AND deleted_at IS NULL;

CREATE TABLE user_roles (
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id         UUID NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    assigned_by     UUID REFERENCES users(id),
    assigned_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, role_id)
);

CREATE TABLE user_sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    refresh_token_hash  TEXT NOT NULL UNIQUE,
    ip_address          INET,
    user_agent          TEXT,
    last_activity_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at          TIMESTAMPTZ NOT NULL,
    revoked_at          TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_user_sessions_user ON user_sessions (user_id) WHERE revoked_at IS NULL;

-- Неизменяемый журнал аудита (append-only)
CREATE TABLE audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    user_id         UUID REFERENCES users(id),
    actor_type      VARCHAR(30) NOT NULL DEFAULT 'USER' CHECK (actor_type IN ('USER', 'EXTERNAL_SIGNER', 'SYSTEM', 'SYNC_1C')),
    action          VARCHAR(80) NOT NULL, -- LOGIN, DOC_SIGN, DOC_VIEW, SOFT_DELETE, STOCK_ISSUE, etc.
    entity_type     VARCHAR(60) NOT NULL,
    entity_id       VARCHAR(64) NOT NULL,
    ip_address      INET,
    user_agent      TEXT,
    details_json    JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX idx_audit_logs_occurred ON audit_logs (occurred_at DESC);
CREATE INDEX idx_audit_logs_entity ON audit_logs (entity_type, entity_id);
CREATE INDEX idx_audit_logs_user ON audit_logs (user_id, occurred_at DESC);

CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only: % is forbidden', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();

CREATE TABLE notifications (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    channel         VARCHAR(20) NOT NULL CHECK (channel IN ('IN_APP', 'TELEGRAM', 'BOTH')),
    category        VARCHAR(50) NOT NULL, -- CONTRACT_EXPIRY, SIGN_REQUEST, TASK_OVERDUE, BATCH_EXPIRY, MEDBOOK_EXPIRY
    title           VARCHAR(255) NOT NULL,
    body            TEXT NOT NULL,
    entity_type     VARCHAR(60),
    entity_id       UUID,
    is_read         BOOLEAN NOT NULL DEFAULT FALSE,
    tg_sent_at      TIMESTAMPTZ,
    tg_error        TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_notifications_user_unread ON notifications (user_id, is_read, created_at DESC);

-- ============================================================================
-- 2. CRM: КОНТРАГЕНТЫ, ОБЪЕКТЫ ОБРАБОТКИ, СДЕЛКИ, ГРАФИК ОБРАБОТОК, ЗАДАЧИ
-- ============================================================================

CREATE TABLE counterparties (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type                VARCHAR(20) NOT NULL CHECK (type IN ('LEGAL', 'INDIVIDUAL', 'IE')), -- ТОО/АО, Физлицо, ИП
    name                VARCHAR(300) NOT NULL,
    short_name          VARCHAR(200),
    bin_iin             CHAR(12) NOT NULL,
    legal_address       TEXT,
    actual_address      TEXT,
    bank_name           VARCHAR(200),
    bik                 VARCHAR(20),
    iik                 VARCHAR(34), -- IBAN KZ...
    kbe                 VARCHAR(5),
    director_name       VARCHAR(255),
    director_position   VARCHAR(150) DEFAULT 'Директор',
    phone               VARCHAR(50),
    email               VARCHAR(255),
    notes               TEXT,
    created_by          UUID REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_counterparties_bin_active ON counterparties (bin_iin) WHERE deleted_at IS NULL;
CREATE INDEX idx_counterparties_name_trgm ON counterparties USING gin (name gin_trgm_ops);

CREATE TABLE counterparty_contacts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    counterparty_id     UUID NOT NULL REFERENCES counterparties(id) ON DELETE CASCADE,
    full_name           VARCHAR(255) NOT NULL,
    position            VARCHAR(150),
    phone               VARCHAR(50),
    email               VARCHAR(255),
    is_primary          BOOLEAN NOT NULL DEFAULT FALSE,
    notes               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE treatment_objects (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    counterparty_id     UUID NOT NULL REFERENCES counterparties(id),
    name                VARCHAR(255) NOT NULL,
    address             TEXT NOT NULL,
    object_type         VARCHAR(40) NOT NULL CHECK (object_type IN ('OFFICE', 'WAREHOUSE', 'HORECA', 'PRODUCTION', 'RESIDENTIAL', 'MEDICAL', 'OTHER')),
    area_sqm            NUMERIC(12, 2) NOT NULL CHECK (area_sqm > 0),
    service_types       TEXT[] NOT NULL DEFAULT '{}', -- {'DISINFECTION','DISINSECTION','DERATIZATION'}
    frequency           VARCHAR(30) NOT NULL CHECK (frequency IN ('ONE_TIME', 'MONTHLY', 'QUARTERLY', 'CUSTOM')),
    contact_person_id   UUID REFERENCES counterparty_contacts(id),
    notes               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE INDEX idx_treatment_objects_cp ON treatment_objects (counterparty_id) WHERE deleted_at IS NULL;

CREATE TABLE deals (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_number         VARCHAR(40) NOT NULL UNIQUE,
    title               VARCHAR(300) NOT NULL,
    counterparty_id     UUID NOT NULL REFERENCES counterparties(id),
    manager_id          UUID NOT NULL REFERENCES users(id),
    stage               VARCHAR(40) NOT NULL DEFAULT 'NEW' CHECK (
                            stage IN ('NEW', 'CALCULATION_KP', 'CONTRACT_REVIEW', 'IN_PROGRESS', 'COMPLETED_AVR', 'ARCHIVED', 'LOST')
                        ),
    budget_kzt          NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (budget_kzt >= 0),
    lead_source         VARCHAR(100),
    loss_reason         TEXT,
    expected_close_date DATE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE INDEX idx_deals_stage ON deals (stage) WHERE deleted_at IS NULL;
CREATE INDEX idx_deals_manager ON deals (manager_id) WHERE deleted_at IS NULL;

CREATE TABLE deal_objects (
    deal_id             UUID NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    object_id           UUID NOT NULL REFERENCES treatment_objects(id) ON DELETE CASCADE,
    PRIMARY KEY (deal_id, object_id)
);

CREATE TABLE deal_stage_history (
    id                  BIGSERIAL PRIMARY KEY,
    deal_id             UUID NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
    from_stage          VARCHAR(40),
    to_stage            VARCHAR(40) NOT NULL,
    changed_by          UUID REFERENCES users(id),
    comment             TEXT,
    changed_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- 3. HR И БРИГАДЫ (Релиз 2, но таблица brigades/employees нужна заранее для связей)
-- ============================================================================

CREATE TABLE employees (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID UNIQUE REFERENCES users(id), -- NULL для выездных рабочих без аккаунта
    employee_category   VARCHAR(20) NOT NULL CHECK (employee_category IN ('OFFICE', 'FIELD_WORKER')),
    full_name           VARCHAR(255) NOT NULL,
    iin                 CHAR(12) NOT NULL,
    phone               VARCHAR(50),
    position            VARCHAR(150) NOT NULL,
    hire_date           DATE NOT NULL,
    dismissal_date      DATE,
    status              VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ON_LEAVE', 'DISMISSED')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE UNIQUE INDEX uq_employees_iin_active ON employees (iin) WHERE deleted_at IS NULL;

CREATE TABLE brigades (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                VARCHAR(150) NOT NULL UNIQUE,
    leader_employee_id  UUID REFERENCES employees(id),
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE brigade_members (
    brigade_id          UUID NOT NULL REFERENCES brigades(id) ON DELETE CASCADE,
    employee_id         UUID NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    joined_at           DATE NOT NULL DEFAULT CURRENT_DATE,
    PRIMARY KEY (brigade_id, employee_id)
);

-- Привязка основной бригады к объекту обработки
ALTER TABLE treatment_objects
    ADD COLUMN assigned_brigade_id UUID REFERENCES brigades(id);

-- График плановых и фактических обработок
CREATE TABLE treatment_schedules (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id             UUID REFERENCES deals(id),
    object_id           UUID NOT NULL REFERENCES treatment_objects(id),
    brigade_id          UUID REFERENCES brigades(id),
    planned_date        DATE NOT NULL,
    completed_at        TIMESTAMPTZ,
    status              VARCHAR(30) NOT NULL DEFAULT 'PLANNED' CHECK (status IN ('PLANNED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'RESCHEDULED')),
    notes               TEXT,
    created_by          UUID REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_treatment_schedules_date ON treatment_schedules (planned_date, status);

-- ============================================================================
-- 4. ДОКУМЕНТЫ, ШАБЛОНЫ, СОГЛАСОВАНИЕ, ЭЦП (NCALayer/SIGEX/NCANode) И АРХИВ
-- ============================================================================

CREATE TABLE document_templates (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code                VARCHAR(60) NOT NULL UNIQUE,
    doc_type            VARCHAR(40) NOT NULL CHECK (doc_type IN ('CONTRACT', 'ADDENDUM', 'AVR', 'INVOICE', 'HR_ORDER', 'WAREHOUSE_WAYBILL')),
    name                VARCHAR(255) NOT NULL,
    html_template       TEXT NOT NULL, -- Jinja2/WeasyPrint шаблон
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE documents (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_number          VARCHAR(80) NOT NULL,
    doc_type            VARCHAR(40) NOT NULL CHECK (
                            doc_type IN (
                                'CONTRACT', 'ADDENDUM', 'AVR', 'INVOICE',
                                'CERTIFICATE', 'SGR', 'SANITARY_CONCLUSION', 'LICENSE',
                                'HR_ORDER', 'WAREHOUSE_WAYBILL', 'OTHER'
                            )
                        ),
    title               VARCHAR(350) NOT NULL,
    counterparty_id     UUID REFERENCES counterparties(id),
    deal_id             UUID REFERENCES deals(id),
    object_id           UUID REFERENCES treatment_objects(id),
    employee_id         UUID REFERENCES employees(id),
    parent_document_id  UUID REFERENCES documents(id), -- например, Договор для Доп.соглашения или АВР
    template_id         UUID REFERENCES document_templates(id),

    status              VARCHAR(40) NOT NULL DEFAULT 'DRAFT' CHECK (
                            status IN (
                                'DRAFT', 'IN_APPROVAL', 'CHANGES_REQUESTED', 'APPROVED_FOR_SIGN',
                                'PARTIALLY_SIGNED', 'SIGNED', 'REJECTED', 'EXPIRED', 'CANCELLED'
                            )
                        ),
    amount_kzt          NUMERIC(14, 2),
    issue_date          DATE,
    valid_from          DATE,
    valid_until         DATE, -- мониторинг истечения за 30 и 14 дней
    requires_eds        BOOLEAN NOT NULL DEFAULT TRUE,
    current_version_id  UUID, -- FK добавляется ниже после создания document_versions
    verify_hash         VARCHAR(64) UNIQUE, -- для публичной проверки QR-кода /verify/:hash

    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_by          UUID REFERENCES users(id)
);

CREATE INDEX idx_documents_type_status ON documents (doc_type, status) WHERE deleted_at IS NULL;
CREATE INDEX idx_documents_cp ON documents (counterparty_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_documents_valid_until ON documents (valid_until) WHERE deleted_at IS NULL AND valid_until IS NOT NULL;
CREATE INDEX idx_documents_title_trgm ON documents USING gin (title gin_trgm_ops);

CREATE TABLE document_versions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_number      INT NOT NULL,
    source_s3_key       TEXT NOT NULL, -- исходный PDF до штампов
    stamped_s3_key      TEXT,          -- итоговый PDF со штампом ЭЦП и QR
    sha256_hash         CHAR(64) NOT NULL,
    file_size_bytes     BIGINT NOT NULL,
    mime_type           VARCHAR(120) NOT NULL DEFAULT 'application/pdf',
    comment             TEXT,
    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, version_number)
);

ALTER TABLE documents
    ADD CONSTRAINT fk_documents_current_version
    FOREIGN KEY (current_version_id) REFERENCES document_versions(id);

-- Маршрут внутреннего согласования
CREATE TABLE approval_steps (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_id          UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    step_order          SMALLINT NOT NULL,
    approver_user_id    UUID REFERENCES users(id),
    approver_role_code  VARCHAR(50),
    status              VARCHAR(30) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'CHANGES_REQUESTED', 'SKIPPED')),
    comment             TEXT,
    acted_by            UUID REFERENCES users(id),
    acted_at            TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_approval_steps_doc ON approval_steps (document_id, version_id, step_order);

-- Сессии подписания (для внутренних пользователей и одноразовых ссылок/QR внешним лицам)
CREATE TABLE signing_sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_id          UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    signer_type         VARCHAR(30) NOT NULL CHECK (signer_type IN ('INTERNAL_USER', 'COUNTERPARTY', 'FIELD_EMPLOYEE')),
    internal_user_id    UUID REFERENCES users(id),
    expected_bin_iin    CHAR(12), -- БИН контрагента или ИИН сотрудника для жесткой проверки сертификата
    signer_name_hint    VARCHAR(255),
    channel             VARCHAR(30) NOT NULL CHECK (channel IN ('NCALAYER', 'EGOV_MOBILE_QR', 'PAPER_SCAN_FALLBACK')),

    -- Для внешних одноразовых ссылок
    token_hash          CHAR(64) UNIQUE,
    pin_code_hash       TEXT, -- опциональный 4-значный PIN/код защиты ссылки
    sigex_doc_id        VARCHAR(120),
    qr_payload_url      TEXT,

    status              VARCHAR(30) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'IN_PROGRESS', 'SIGNED', 'REJECTED', 'EXPIRED', 'REVOKED')),
    expires_at          TIMESTAMPTZ NOT NULL,
    completed_at        TIMESTAMPTZ,
    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_signing_sessions_doc ON signing_sessions (document_id, status);

-- Валидированные подписи ЭЦП (хранение CMS/XML и метаданных сертификата от NCANode)
CREATE TABLE eds_signatures (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id             UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    version_id              UUID NOT NULL REFERENCES document_versions(id) ON DELETE RESTRICT,
    signing_session_id      UUID REFERENCES signing_sessions(id),
    signer_type             VARCHAR(30) NOT NULL,
    signature_format        VARCHAR(10) NOT NULL CHECK (signature_format IN ('CMS', 'XML')),
    signature_s3_key        TEXT NOT NULL,

    -- Извлеченные из X.509 сертификата поля (NCANode)
    cert_subject_cn         VARCHAR(255) NOT NULL,
    cert_iin                CHAR(12),
    cert_bin                CHAR(12),
    cert_serial_number      VARCHAR(128) NOT NULL,
    cert_issuer             TEXT,
    cert_valid_from         TIMESTAMPTZ,
    cert_valid_to           TIMESTAMPTZ,

    -- Результаты проверки НУЦ РК
    ocsp_status             VARCHAR(30) NOT NULL, -- GOOD / REVOKED / UNKNOWN
    tsp_timestamp           TIMESTAMPTZ,
    ncanode_raw_response    JSONB NOT NULL,
    signed_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    signer_ip               INET
);

CREATE INDEX idx_eds_signatures_doc ON eds_signatures (document_id);

-- Запрет физического удаления документов, по которым есть ЭЦП
CREATE OR REPLACE FUNCTION prevent_signed_doc_hard_delete()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM eds_signatures WHERE document_id = OLD.id) THEN
        RAISE EXCEPTION 'Physical deletion of signed document % is forbidden; use Soft Delete (Admin only)', OLD.id;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_documents_no_hard_delete
BEFORE DELETE ON documents
FOR EACH ROW EXECUTE FUNCTION prevent_signed_doc_hard_delete();

-- ============================================================================
-- 5. СЧЕТА НА ОПЛАТУ И ОПЛАТЫ (Расширение ТЗ для синхронизации с 1С)
-- ============================================================================

CREATE TABLE invoices (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_number      VARCHAR(60) NOT NULL UNIQUE,
    counterparty_id     UUID NOT NULL REFERENCES counterparties(id),
    deal_id             UUID REFERENCES deals(id),
    contract_doc_id     UUID REFERENCES documents(id),
    avr_doc_id          UUID REFERENCES documents(id),
    pdf_document_id     UUID REFERENCES documents(id),
    issue_date          DATE NOT NULL DEFAULT CURRENT_DATE,
    due_date            DATE NOT NULL,
    amount_kzt          NUMERIC(14, 2) NOT NULL CHECK (amount_kzt > 0),
    paid_amount_kzt     NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (paid_amount_kzt >= 0),
    payment_status      VARCHAR(30) NOT NULL DEFAULT 'UNPAID' CHECK (payment_status IN ('UNPAID', 'PARTIALLY_PAID', 'PAID', 'OVERDUE', 'CANCELLED')),
    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE payments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id          UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    payment_date        DATE NOT NULL,
    amount_kzt          NUMERIC(14, 2) NOT NULL CHECK (amount_kzt > 0),
    reference_number    VARCHAR(100),
    source              VARCHAR(20) NOT NULL DEFAULT '1C_SYNC' CHECK (source IN ('1C_SYNC', 'MANUAL')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- 6. ЗАДАЧИ И ПОРУЧЕНИЯ
-- ============================================================================

CREATE TABLE tasks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title               VARCHAR(300) NOT NULL,
    description         TEXT,
    priority            VARCHAR(20) NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')),
    status              VARCHAR(20) NOT NULL DEFAULT 'TODO' CHECK (status IN ('TODO', 'IN_PROGRESS', 'DONE', 'CANCELLED')),
    assignee_id         UUID NOT NULL REFERENCES users(id),
    creator_id          UUID NOT NULL REFERENCES users(id),
    due_at              TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,

    -- Контекстная привязка
    counterparty_id     UUID REFERENCES counterparties(id),
    deal_id             UUID REFERENCES deals(id),
    document_id         UUID REFERENCES documents(id),
    purchase_request_id UUID, -- FK добавится после создания purchase_requests

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ
);

CREATE INDEX idx_tasks_assignee_status ON tasks (assignee_id, status, due_at) WHERE deleted_at IS NULL;

CREATE TABLE task_checklist_items (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id             UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    title               VARCHAR(255) NOT NULL,
    is_done             BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order          SMALLINT NOT NULL DEFAULT 0
);

-- ============================================================================
-- 7. СКЛАД, ПАРТИИ И ЗАЯВКИ НА ЗАКУП (Релиз 2)
-- ============================================================================

CREATE TABLE nomenclature (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sku                 VARCHAR(60) NOT NULL UNIQUE,
    name                VARCHAR(255) NOT NULL,
    category            VARCHAR(30) NOT NULL CHECK (category IN ('DISINFECTANT', 'RODENTICIDE', 'INSECTICIDE', 'PPE', 'EQUIPMENT', 'CONSUMABLE')),
    base_unit           VARCHAR(20) NOT NULL, -- мл, г, шт
    pack_unit           VARCHAR(40) NOT NULL, -- канистра, флакон, упаковка, шт
    pack_to_base_ratio  NUMERIC(12, 4) NOT NULL DEFAULT 1 CHECK (pack_to_base_ratio > 0), -- 1 канистра = 5000 мл
    min_stock_base      NUMERIC(14, 4) NOT NULL DEFAULT 0, -- неснижаемый минимум для автосигнала закупа
    default_norm_per_sqm NUMERIC(12, 4), -- норма расхода в базовых единицах на 1 м2
    sgr_document_id     UUID REFERENCES documents(id), -- ссылка на СГР в цифровом архиве
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE warehouse_batches (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nomenclature_id     UUID NOT NULL REFERENCES nomenclature(id),
    batch_number        VARCHAR(100) NOT NULL,
    manufactured_date   DATE,
    expiry_date         DATE, -- уведомления за 60 и 30 дней
    initial_qty_base    NUMERIC(14, 4) NOT NULL CHECK (initial_qty_base > 0),
    current_qty_base    NUMERIC(14, 4) NOT NULL CHECK (current_qty_base >= 0),
    unit_cost_kzt       NUMERIC(14, 2),
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    supplier_id         UUID REFERENCES counterparties(id),
    created_by          UUID NOT NULL REFERENCES users(id)
);

CREATE INDEX idx_batches_expiry ON warehouse_batches (expiry_date) WHERE current_qty_base > 0 AND expiry_date IS NOT NULL;
CREATE INDEX idx_batches_nom ON warehouse_batches (nomenclature_id) WHERE current_qty_base > 0;

CREATE TABLE stock_movements (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    movement_type       VARCHAR(30) NOT NULL CHECK (movement_type IN ('RECEIPT', 'ISSUE_TO_BRIGADE', 'RETURN', 'WRITE_OFF_TREATMENT', 'WRITE_OFF_EXPIRED', 'ADJUSTMENT')),
    nomenclature_id     UUID NOT NULL REFERENCES nomenclature(id),
    batch_id            UUID REFERENCES warehouse_batches(id),
    qty_base            NUMERIC(14, 4) NOT NULL CHECK (qty_base <> 0), -- + приход/возврат, - расход/списание
    brigade_id          UUID REFERENCES brigades(id),
    employee_id         UUID REFERENCES employees(id),
    treatment_schedule_id UUID REFERENCES treatment_schedules(id),
    waybill_doc_id      UUID REFERENCES documents(id), -- накладная с возможным QR-подписанием
    comment             TEXT,
    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_stock_movements_nom_date ON stock_movements (nomenclature_id, created_at DESC);

CREATE TABLE purchase_requests (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_number      VARCHAR(60) NOT NULL UNIQUE,
    status              VARCHAR(30) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'ON_APPROVAL', 'APPROVED', 'REJECTED', 'ORDERED', 'RECEIVED', 'CANCELLED')),
    total_budget_kzt    NUMERIC(14, 2) NOT NULL DEFAULT 0,
    trigger_type        VARCHAR(20) NOT NULL DEFAULT 'MANUAL' CHECK (trigger_type IN ('MANUAL', 'AUTO_MIN_STOCK')),
    justification       TEXT,
    created_by          UUID NOT NULL REFERENCES users(id),
    approved_by         UUID REFERENCES users(id),
    approved_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE tasks
    ADD CONSTRAINT fk_tasks_purchase_request
    FOREIGN KEY (purchase_request_id) REFERENCES purchase_requests(id);

CREATE TABLE purchase_request_items (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purchase_request_id UUID NOT NULL REFERENCES purchase_requests(id) ON DELETE CASCADE,
    nomenclature_id     UUID NOT NULL REFERENCES nomenclature(id),
    qty_base            NUMERIC(14, 4) NOT NULL CHECK (qty_base > 0),
    estimated_price_kzt NUMERIC(14, 2)
);

-- ============================================================================
-- 8. КАДРЫ: МЕДКНИЖКИ, ДОПУСКИ, ОТПУСКА, ПРИКАЗЫ (Релиз 2)
-- ============================================================================

CREATE TABLE employee_medical_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id         UUID NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    record_type         VARCHAR(40) NOT NULL CHECK (record_type IN ('SANITARY_BOOK', 'MEDICAL_EXAM', 'CHEMICAL_PERMIT', 'SAFETY_BRIEFING')),
    document_number     VARCHAR(100),
    issued_date         DATE NOT NULL,
    expiry_date         DATE NOT NULL,
    scan_s3_key         TEXT,
    notes               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_emp_med_expiry ON employee_medical_records (expiry_date);

CREATE TABLE employee_leaves (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id         UUID NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    leave_type          VARCHAR(30) NOT NULL CHECK (leave_type IN ('VACATION', 'SICK_LEAVE', 'BUSINESS_TRIP', 'UNPAID')),
    start_date          DATE NOT NULL,
    end_date            DATE NOT NULL CHECK (end_date >= start_date),
    order_doc_id        UUID REFERENCES documents(id),
    notes               TEXT,
    created_by          UUID NOT NULL REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- 9. ИНТЕГРАЦИЯ С 1С:БУХГАЛТЕРИЯ 8.3
-- ============================================================================

CREATE TABLE external_mappings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    system_name         VARCHAR(30) NOT NULL DEFAULT '1C_KZ',
    entity_type         VARCHAR(50) NOT NULL, -- counterparty, document, invoice, nomenclature, employee
    local_id            UUID NOT NULL,
    external_id         VARCHAR(128) NOT NULL, -- Ref_Key (GUID) в 1С
    external_code       VARCHAR(64),
    last_synced_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (system_name, entity_type, local_id),
    UNIQUE (system_name, entity_type, external_id)
);

CREATE TABLE sync_logs (
    id                  BIGSERIAL PRIMARY KEY,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at         TIMESTAMPTZ,
    direction           VARCHAR(20) NOT NULL CHECK (direction IN ('1C_TO_CRM', 'CRM_TO_1C', 'BIDIRECTIONAL')),
    entity_type         VARCHAR(50) NOT NULL,
    records_total       INT NOT NULL DEFAULT 0,
    records_success     INT NOT NULL DEFAULT 0,
    records_failed      INT NOT NULL DEFAULT 0,
    status              VARCHAR(20) NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED')),
    error_details       JSONB NOT NULL DEFAULT '[]'::jsonb
);

-- ============================================================================
-- 10. ТРИГГЕРЫ updated_at
-- ============================================================================
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'users', 'counterparties', 'counterparty_contacts', 'treatment_objects',
        'deals', 'employees', 'brigades', 'treatment_schedules',
        'document_templates', 'documents', 'invoices', 'tasks',
        'nomenclature', 'purchase_requests', 'employee_medical_records'
    ]
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at();',
            t, t
        );
    END LOOP;
END;
$$;
