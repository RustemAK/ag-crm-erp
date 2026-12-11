import asyncio
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session_factory
from app.core.rbac import PERMISSIONS, ROLE_PERMISSIONS_MAP, ROLES
from app.core.security import hash_password
from app.modules.auth.models import Permission, Role, RolePermission, User, UserRole
from app.modules.documents.models import DocumentTemplate


async def seed_rbac(db: AsyncSession) -> dict[str, Role]:
    roles_by_code: dict[str, Role] = {}
    for spec in ROLES:
        res = await db.execute(select(Role).where(Role.code == spec.code))
        role = res.scalar_one_or_none()
        if not role:
            role = Role(
                code=spec.code,
                name_ru=spec.name_ru,
                name_kk=spec.name_kk,
                description=spec.description,
            )
            db.add(role)
            await db.flush()
        roles_by_code[spec.code] = role

    perms_by_code: dict[str, Permission] = {}
    for spec in PERMISSIONS:
        res = await db.execute(select(Permission).where(Permission.code == spec.code))
        perm = res.scalar_one_or_none()
        if not perm:
            perm = Permission(
                code=spec.code,
                module=spec.module,
                description=spec.description,
            )
            db.add(perm)
            await db.flush()
        perms_by_code[spec.code] = perm

    for role_code, perm_codes in ROLE_PERMISSIONS_MAP.items():
        role = roles_by_code[role_code]
        for perm_code in perm_codes:
            perm = perms_by_code[perm_code]
            existing = await db.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == perm.id,
                )
            )
            if not existing.scalar_one_or_none():
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    await db.flush()
    return roles_by_code


async def seed_initial_admin(db: AsyncSession, roles_by_code: dict[str, Role]) -> User:
    admin_email = os.getenv("SEED_ADMIN_EMAIL", "admin@ag-disinfection.kz")
    admin_password = os.getenv("SEED_ADMIN_PASSWORD", "")
    admin_name = os.getenv("SEED_ADMIN_NAME", "Системный Администратор")

    res = await db.execute(
        select(User).where(User.email == admin_email, User.deleted_at.is_(None))
    )
    user = res.scalar_one_or_none()
    if not user:
        if settings.is_production and (
            not admin_password or admin_password == "Admin12345!" or "CHANGE_ME" in admin_password
        ):
            raise RuntimeError(
                "SEED_ADMIN_PASSWORD must be set to a strong non-default value in production"
            )
        effective_password = admin_password or "Admin12345!"
        user = User(
            email=admin_email,
            password_hash=hash_password(effective_password),
            full_name=admin_name,
            preferred_lang="ru",
            is_active=True,
        )
        db.add(user)
        await db.flush()

    admin_role = roles_by_code["ADMIN"]
    existing_ur = await db.execute(
        select(UserRole).where(
            UserRole.user_id == user.id,
            UserRole.role_id == admin_role.id,
        )
    )
    if not existing_ur.scalar_one_or_none():
        db.add(UserRole(user_id=user.id, role_id=admin_role.id))

    await db.flush()
    return user


async def seed_templates(db: AsyncSession) -> None:
    contract_html = """<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 14pt; }
h2 { font-size: 11pt; color: #065f46; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { border: 1px solid #cbd5e1; padding: 6px; text-align: left; }
th { background-color: #ecfdf5; }
</style></head><body>
<h1 align="center">ДОГОВОР НА ОКАЗАНИЕ УСЛУГ № {{ doc_number }}</h1>
<p align="center"><b>г. Астана</b> &nbsp;&nbsp;&nbsp; Дата составления: <b>{{ issue_date }}</b></p>
<hr/>
<p><b>{{ company_name }}</b> (БИН {{ company_bin }}), именуемое в дальнейшем <b>«Исполнитель»</b>, в лице Директора, действующего на основании Устава, с одной стороны, и <b>{{ counterparty_name or 'Заказчик' }}</b> (БИН/ИИН {{ counterparty_bin or '—' }}), именуемое в дальнейшем <b>«Заказчик»</b>, с другой стороны, заключили настоящий Договор о нижеследующем:</p>
<h2>1. Предмет договора</h2>
<p>1.1. Исполнитель обязуется оказать услуги по профессиональной санитарной обработке (дезинфекция, дезинсекция, дератизация) в соответствии с предметом: <b>{{ title }}</b>, а Заказчик обязуется принять и оплатить оказанные услуги.</p>
<p>1.2. Все применяемые препараты имеют действующие Свидетельства о государственной регистрации (СГР) РК и безопасны для людей и имущества при соблюдении регламента.</p>
<h2>2. Стоимость услуг и порядок расчетов</h2>
<p>2.1. Общая стоимость услуг по настоящему Договору составляет <b>{{ amount_kzt }} KZT</b>.</p>
<p>2.2. Оплата производится безналичным перечислением на расчетный счет Исполнителя на основании выставленного счета и подписанного Акта выполненных работ (АВР).</p>
<h2>3. Срок действия договора</h2>
<p>3.1. Настоящий Договор вступает в силу с даты подписания ЭЦП обеими сторонами и действует с <b>{{ valid_from or issue_date }}</b> по <b>{{ valid_until or 'до полного исполнения обязательств' }}</b>.</p>
<h2>4. Реквизиты и подписи сторон</h2>
<table>
<tr><th>Исполнитель</th><th>Заказчик</th></tr>
<tr>
<td><b>{{ company_name }}</b><br/>БИН: {{ company_bin }}<br/>Республика Казахстан<br/>Подпись: ЭЦП РК</td>
<td><b>{{ counterparty_name or '—' }}</b><br/>БИН/ИИН: {{ counterparty_bin or '—' }}<br/>Адрес: {{ counterparty_address or '—' }}<br/>Банк: {{ counterparty_bank or '—' }} | БИК: {{ counterparty_bik or '—' }}<br/>ИИК: {{ counterparty_iik or '—' }}<br/>Подпись: ЭЦП РК</td>
</tr>
</table>
</body></html>"""

    avr_html = """<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 13pt; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { border: 1px solid #cbd5e1; padding: 6px; text-align: left; }
th { background-color: #ecfdf5; }
</style></head><body>
<h1 align="center">АКТ ВЫПОЛНЕННЫХ РАБОТ (ОКАЗАННЫХ УСЛУГ) № {{ doc_number }}</h1>
<p align="center">Дата составления: <b>{{ issue_date }}</b></p>
<hr/>
<p><b>Исполнитель:</b> {{ company_name }} (БИН {{ company_bin }})</p>
<p><b>Заказчик:</b> {{ counterparty_name or '—' }} (БИН/ИИН {{ counterparty_bin or '—' }})</p>
<p><b>Адрес заказчика:</b> {{ counterparty_address or '—' }}</p>
<table>
<tr><th>№</th><th>Наименование работ / услуг</th><th>Ед. изм.</th><th>Кол-во</th><th>Стоимость (KZT)</th></tr>
<tr><td>1</td><td>{{ title }}</td><td>усл.</td><td>1</td><td><b>{{ amount_kzt }}</b></td></tr>
<tr><td colspan="4"><b>Итого к оплате (KZT):</b></td><td><b>{{ amount_kzt }}</b></td></tr>
</table>
<p>Вышеперечисленные услуги выполнены полностью и в срок. Заказчик претензий по объему, качеству и срокам оказания услуг не имеет.</p>
<table>
<tr><th>Сдал (Исполнитель)</th><th>Принял (Заказчик)</th></tr>
<tr><td>{{ company_name }}<br/>БИН: {{ company_bin }}<br/>Подписано ЭЦП РК</td><td>{{ counterparty_name or '—' }}<br/>БИН/ИИН: {{ counterparty_bin or '—' }}<br/>Подписано ЭЦП РК</td></tr>
</table>
</body></html>"""

    invoice_html = """<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 13pt; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { border: 1px solid #cbd5e1; padding: 6px; text-align: left; }
th { background-color: #ecfdf5; }
</style></head><body>
<h1 align="center">СЧЕТ НА ОПЛАТУ № {{ doc_number }} от {{ issue_date }}</h1>
<hr/>
<table>
<tr><th>Поставщик</th><th>БИН поставщика</th><th>Валюта</th></tr>
<tr><td><b>{{ company_name }}</b></td><td>{{ company_bin }}</td><td>KZT (Тенге)</td></tr>
</table>
<p><b>Покупатель:</b> {{ counterparty_name or '—' }} (БИН/ИИН {{ counterparty_bin or '—' }}), {{ counterparty_address or '' }}</p>
<table>
<tr><th>№</th><th>Назначение платежа</th><th>Сумма к оплате (KZT)</th></tr>
<tr><td>1</td><td>{{ title }}</td><td><b>{{ amount_kzt }}</b></td></tr>
</table>
<p><b>Всего к оплате: {{ amount_kzt }} KZT</b></p>
</body></html>"""

    order_html = """<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 13pt; }
</style></head><body>
<p align="center"><b>{{ company_name }} (БИН {{ company_bin }})</b></p>
<hr/>
<h1 align="center">ПРИКАЗ № {{ doc_number }}</h1>
<p align="center">г. Астана &nbsp;&nbsp;&nbsp; Дата: <b>{{ issue_date }}</b></p>
<p><b>О кадровом / организационном действии:</b></p>
<p>{{ title }}</p>
<p>Основание: производственная необходимость и график работы выездных бригад ТОО «AG DISINFECTION SERVICES».</p>
<hr/>
<p><b>Директор ТОО «AG DISINFECTION SERVICES»</b> ______________________ (Подпись ЭЦП РК)</p>
</body></html>"""

    defaults = [
        ("CONTRACT_DEFAULT", "CONTRACT", "Типовой договор на дезинфекцию / дератизацию", contract_html),
        ("AVR_DEFAULT", "AVR", "Акт выполненных работ (АВР)", avr_html),
        ("INVOICE_DEFAULT", "INVOICE", "Счет на оплату", invoice_html),
        ("HR_ORDER_DEFAULT", "HR_ORDER", "Кадровый приказ", order_html),
    ]
    for code, doc_type, name, html in defaults:
        res = await db.execute(select(DocumentTemplate).where(DocumentTemplate.code == code))
        existing = res.scalar_one_or_none()
        if existing is None:
            db.add(
                DocumentTemplate(
                    code=code,
                    doc_type=doc_type,
                    name=name,
                    html_template=html,
                    is_active=True,
                )
            )
        elif "<style>" not in existing.html_template:
            existing.html_template = html
    await db.flush()


async def run_seed() -> None:
    async with async_session_factory() as db:
        roles = await seed_rbac(db)
        await seed_initial_admin(db, roles)
        await seed_templates(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(run_seed())
