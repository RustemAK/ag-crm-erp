export function labelOf(map: Record<string, string>, code: string | null | undefined): string {
  if (!code) return "—";
  return map[code] || code;
}

export const COUNTERPARTY_TYPE_LABELS: Record<string, string> = {
  LEGAL: "ТОО / АО",
  IE: "ИП",
  INDIVIDUAL: "Физлицо",
};

export const OBJECT_TYPE_LABELS: Record<string, string> = {
  OFFICE: "Офис",
  WAREHOUSE: "Склад",
  HORECA: "HoReCa",
  PRODUCTION: "Производство",
  MEDICAL: "Мед. учреждение",
  RESIDENTIAL: "Жилой фонд",
  OTHER: "Другое",
};

export const FREQUENCY_LABELS: Record<string, string> = {
  ONE_TIME: "Разовая",
  MONTHLY: "Ежемесячно",
  QUARTERLY: "Ежеквартально",
  CUSTOM: "По графику",
};

export const SCHEDULE_STATUS_LABELS: Record<string, string> = {
  PLANNED: "Запланировано",
  IN_PROGRESS: "В работе",
  COMPLETED: "Выполнено",
  RESCHEDULED: "Перенесено",
  CANCELLED: "Отменено",
};

export const DOC_TYPE_LABELS: Record<string, string> = {
  CONTRACT: "Договор",
  ADDENDUM: "Доп. соглашение",
  AVR: "Акт (АВР)",
  INVOICE: "Счёт на оплату",
  CERTIFICATE: "Сертификат",
  SGR: "СГР",
  SANITARY_CONCLUSION: "Сан.-эпид. заключение",
  LICENSE: "Лицензия",
  HR_ORDER: "Кадровый приказ",
  WAREHOUSE_WAYBILL: "Накладная склада",
  OTHER: "Прочий документ",
};

export const DOC_STATUS_LABELS: Record<string, string> = {
  DRAFT: "Черновик",
  IN_APPROVAL: "На согласовании",
  CHANGES_REQUESTED: "На доработке",
  APPROVED_FOR_SIGN: "Готов к подписанию ЭЦП",
  PARTIALLY_SIGNED: "Подписан 1-й стороной",
  SIGNED: "Подписан ЭЦП",
  REJECTED: "Отклонён",
  EXPIRED: "Истёк срок",
  CANCELLED: "Отменён",
};

export const APPROVAL_STATUS_LABELS: Record<string, string> = {
  PENDING: "Ожидает",
  APPROVED: "Согласовано",
  CHANGES_REQUESTED: "На доработку",
  REJECTED: "Отклонено",
  SKIPPED: "Пропущено",
};

export const ROLE_LABELS: Record<string, string> = {
  ADMIN: "Администратор",
  DIRECTOR: "Директор",
  MANAGER: "Менеджер",
  ACCOUNTANT_LAWYER: "Бухгалтер / Юрист",
  WAREHOUSE: "Кладовщик / Снабженец",
  HR: "HR-менеджер",
};

export const INVOICE_STATUS_LABELS: Record<string, string> = {
  UNPAID: "Не оплачен",
  PARTIALLY_PAID: "Частично оплачен",
  PAID: "Оплачен",
  OVERDUE: "Просрочен",
  CANCELLED: "Отменён",
};

export const TASK_PRIORITY_LABELS: Record<string, string> = {
  LOW: "Низкий",
  MEDIUM: "Средний",
  HIGH: "Высокий",
  URGENT: "Срочный",
};

export const TASK_STATUS_LABELS: Record<string, string> = {
  OPEN: "Открыта",
  TODO: "К выполнению",
  IN_PROGRESS: "В работе",
  DONE: "Завершена",
  CANCELLED: "Отменена",
};

export const EMPLOYEE_CATEGORY_LABELS: Record<string, string> = {
  FIELD_WORKER: "Выездной рабочий",
  OFFICE: "Офисный сотрудник",
};

export const EMPLOYEE_STATUS_LABELS: Record<string, string> = {
  ACTIVE: "Работает",
  ON_LEAVE: "В отпуске",
  DISMISSED: "Уволен",
};

export const LEAVE_TYPE_LABELS: Record<string, string> = {
  VACATION: "Отпуск",
  SICK_LEAVE: "Больничный",
  BUSINESS_TRIP: "Командировка",
  UNPAID: "Без сохранения ЗП",
};

export const MEDICAL_TYPE_LABELS: Record<string, string> = {
  SANITARY_BOOK: "Медкнижка",
  CHEMICAL_PERMIT: "Допуск к препаратам",
  SAFETY_BRIEFING: "Инструктаж ТБ",
  MEDICAL_CHECKUP: "Медосмотр",
};

export const EXPIRY_STATUS_LABELS: Record<string, string> = {
  OK: "В норме",
  WARNING_60D: "Истекает (<60 дн.)",
  CRITICAL_30D: "Критично (<30 дн.)",
  EXPIRED: "Просрочено",
};

export const MOVEMENT_TYPE_LABELS: Record<string, string> = {
  RECEIPT: "Приход",
  ISSUE_TO_BRIGADE: "Выдача бригаде",
  WRITE_OFF_TREATMENT: "Списание по обработке",
  WRITE_OFF_EXPIRED: "Списание (просрочено)",
  ADJUSTMENT: "Корректировка",
};

export const PURCHASE_TRIGGER_LABELS: Record<string, string> = {
  AUTO_MIN_STOCK: "Авто (мин. остаток)",
  MANUAL: "Вручную",
};

export const PURCHASE_STATUS_LABELS: Record<string, string> = {
  DRAFT: "Черновик",
  ON_APPROVAL: "На согласовании",
  APPROVED: "Утверждена",
  REJECTED: "Отклонена",
  ORDERED: "Заказана",
  RECEIVED: "Оприходована",
};
