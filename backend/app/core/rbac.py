from dataclasses import dataclass


@dataclass(frozen=True)
class RoleSpec:
    code: str
    name_ru: str
    name_kk: str
    description: str


@dataclass(frozen=True)
class PermissionSpec:
    code: str
    module: str
    description: str


ROLES: tuple[RoleSpec, ...] = (
    RoleSpec(
        code="ADMIN",
        name_ru="Администратор",
        name_kk="Әкімші",
        description="Полный доступ ко всем модулям, пользователям, ролям и мягкому удалению из архива",
    ),
    RoleSpec(
        code="DIRECTOR",
        name_ru="Директор",
        name_kk="Директор",
        description="Согласование, подписание ЭЦП, дашборд руководителя, аудит",
    ),
    RoleSpec(
        code="MANAGER",
        name_ru="Менеджер",
        name_kk="Менеджер",
        description="CRM: контрагенты, объекты обработки, канбан сделок, черновики договоров/АВР",
    ),
    RoleSpec(
        code="ACCOUNTANT_LAWYER",
        name_ru="Бухгалтер / Юрист",
        name_kk="Есепші / Заңгер",
        description="Проверка и согласование договоров/АВР, счета и оплаты, архив, заявки на закуп",
    ),
    RoleSpec(
        code="WAREHOUSE",
        name_ru="Кладовщик / Снабженец",
        name_kk="Қоймашы / Жабдықтаушы",
        description="Склад, партии, выдача бригадам, списание, заявки на закуп",
    ),
    RoleSpec(
        code="HR",
        name_ru="HR-менеджер",
        name_kk="HR-менеджер",
        description="Штат сотрудников, бригады, медкнижки, допуски ТБ, отпуска и кадровые приказы",
    ),
)


PERMISSIONS: tuple[PermissionSpec, ...] = (
    # Admin / Users / Audit / Settings
    PermissionSpec("users.read", "auth", "Просмотр списка пользователей и ролей"),
    PermissionSpec("users.write", "auth", "Создание, редактирование и назначение ролей пользователям"),
    PermissionSpec("audit.read", "audit", "Просмотр неизменяемого журнала аудита"),
    PermissionSpec("settings.write", "admin", "Управление настройками системы"),
    PermissionSpec("sync_1c.read", "sync_1c", "Просмотр логов синхронизации с 1С"),
    PermissionSpec("sync_1c.write", "sync_1c", "Запуск и настройка синхронизации с 1С"),
    # Dashboard
    PermissionSpec("dashboard.read", "dashboard", "Полный дашборд руководителя"),
    PermissionSpec("dashboard.read_finance", "dashboard", "Финансовый/документный срез дашборда"),
    # CRM
    PermissionSpec("crm.counterparties.read", "crm", "Просмотр контрагентов и объектов"),
    PermissionSpec("crm.counterparties.write", "crm", "Создание и редактирование контрагентов и объектов"),
    PermissionSpec("crm.counterparties.edit_requisites", "crm", "Редактирование банковских реквизитов контрагента"),
    PermissionSpec("crm.deals.read", "crm", "Просмотр сделок и графика обработок"),
    PermissionSpec("crm.deals.write", "crm", "Управление сделками и графиком обработок"),
    # Documents & EDS & Archive
    PermissionSpec("documents.read", "documents", "Просмотр договоров, АВР и согласований"),
    PermissionSpec("documents.templates.read", "documents", "Просмотр и выбор шаблонов документов"),
    PermissionSpec("documents.templates.write", "documents", "Создание и редактирование шаблонов документов"),
    PermissionSpec("documents.write", "documents", "Создание и редактирование черновиков документов"),
    PermissionSpec("documents.submit_approval", "documents", "Отправка документов на согласование"),
    PermissionSpec("documents.approve", "documents", "Согласование и отклонение документов"),
    PermissionSpec("documents.sign_internal", "eds", "Внутреннее подписание ЭЦП через NCALayer"),
    PermissionSpec("documents.external_sign_link", "eds", "Выпуск QR/одноразовой ссылки для внешнего подписания"),
    PermissionSpec("archive.read", "archive", "Просмотр и скачивание документов в цифровом архиве"),
    PermissionSpec("archive.soft_delete", "archive", "Мягкое удаление документов из архива (только Admin)"),
    # Billing
    PermissionSpec("billing.read", "billing", "Просмотр счетов на оплату и оплат"),
    PermissionSpec("billing.write", "billing", "Создание счетов и фиксация оплат"),
    # Tasks
    PermissionSpec("tasks.read", "tasks", "Просмотр задач"),
    PermissionSpec("tasks.write", "tasks", "Создание и выполнение своих задач"),
    PermissionSpec("tasks.manage_all", "tasks", "Управление всеми задачами и поручениями"),
    # Warehouse
    PermissionSpec("warehouse.read", "warehouse", "Просмотр остатков и партий склада"),
    PermissionSpec("warehouse.write", "warehouse", "Приемка, выдача бригадам и списание ТМЦ"),
    PermissionSpec("warehouse.purchase.create", "warehouse", "Создание заявок на закуп"),
    PermissionSpec("warehouse.purchase.approve", "warehouse", "Согласование заявок на закуп"),
    # HR
    PermissionSpec("hr.read", "hr", "Просмотр сотрудников, бригад и медкнижек"),
    PermissionSpec("hr.write", "hr", "Управление штатом, бригадами, медкнижками и отпусками"),
    PermissionSpec("hr.orders.sign", "hr", "Подписание кадровых приказов ЭЦП"),
)

ALL_PERMISSION_CODES: tuple[str, ...] = tuple(p.code for p in PERMISSIONS)

ROLE_PERMISSIONS_MAP: dict[str, tuple[str, ...]] = {
    "ADMIN": ALL_PERMISSION_CODES,
    "DIRECTOR": (
        "users.read",
        "audit.read",
        "sync_1c.read",
        "dashboard.read",
        "crm.counterparties.read",
        "crm.deals.read",
        "documents.read",
        "documents.templates.read",
        "documents.approve",
        "documents.sign_internal",
        "documents.external_sign_link",
        "archive.read",
        "billing.read",
        "tasks.read",
        "tasks.write",
        "tasks.manage_all",
        "warehouse.read",
        "warehouse.purchase.approve",
        "hr.read",
        "hr.orders.sign",
    ),
    "MANAGER": (
        "crm.counterparties.read",
        "crm.counterparties.write",
        "crm.deals.read",
        "crm.deals.write",
        "documents.read",
        "documents.templates.read",
        "documents.write",
        "documents.submit_approval",
        "documents.external_sign_link",
        "archive.read",
        "billing.read",
        "billing.write",
        "tasks.read",
        "tasks.write",
        "warehouse.read",
        "hr.read",
    ),
    "ACCOUNTANT_LAWYER": (
        "dashboard.read_finance",
        "crm.counterparties.read",
        "crm.counterparties.edit_requisites",
        "crm.deals.read",
        "documents.read",
        "documents.templates.read",
        "documents.write",
        "documents.approve",
        "documents.external_sign_link",
        "archive.read",
        "billing.read",
        "billing.write",
        "tasks.read",
        "tasks.write",
        "warehouse.read",
        "warehouse.purchase.approve",
        "hr.read",
    ),
    "WAREHOUSE": (
        "documents.external_sign_link",
        "archive.read",
        "tasks.read",
        "tasks.write",
        "warehouse.read",
        "warehouse.write",
        "warehouse.purchase.create",
        "hr.read",
    ),
    "HR": (
        "documents.external_sign_link",
        "archive.read",
        "tasks.read",
        "tasks.write",
        "hr.read",
        "hr.write",
    ),
}
