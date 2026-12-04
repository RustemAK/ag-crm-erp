"""Idempotent demo/test data seeder for local testing of all CRM/ERP modules."""

import asyncio
import base64
import secrets
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, text

from app.core import models_registry  # noqa: F401
from app.core.config import settings
from app.core.database import Base, async_session_factory, engine
from app.core.pdf import StampSignerInfo, html_to_pdf_bytes, render_html, stamp_pdf_with_eds
from app.core.security import hash_password
from app.core.seed import seed_initial_admin, seed_rbac, seed_templates
from app.core.sequences import next_sequence_number
from app.core.storage import get_storage, sha256_hex
from app.modules.audit.models import Notification
from app.modules.audit.service import record_audit
from app.modules.auth.models import Role, User, UserRole
from app.modules.billing.models import Invoice, Payment
from app.modules.crm.models import (
    Counterparty,
    CounterpartyContact,
    Deal,
    DealObject,
    DealStageHistory,
    TreatmentObject,
    TreatmentSchedule,
)
from app.modules.documents.models import (
    ApprovalStep,
    Document,
    DocumentTemplate,
    DocumentVersion,
    EdsSignature,
)
from app.modules.hr.models import (
    Brigade,
    BrigadeMember,
    Employee,
    EmployeeLeave,
    EmployeeMedicalRecord,
)
from app.modules.sync_1c.models import SyncLog
from app.modules.tasks.models import Task, TaskChecklistItem
from app.modules.warehouse.models import (
    Nomenclature,
    PurchaseRequest,
    PurchaseRequestItem,
    StockMovement,
    WarehouseBatch,
)


async def seed_demo_data() -> dict[str, str]:
    if settings.DATABASE_URL.startswith("sqlite"):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async with async_session_factory() as db:
        roles = await seed_rbac(db)
        admin = await seed_initial_admin(db, roles)
        await seed_templates(db)
        await db.commit()

        # Check if demo counterparty already exists to keep script idempotent
        existing_cp = (
            await db.execute(select(Counterparty).where(Counterparty.bin_iin == "160840005555"))
        ).scalar_one_or_none()
        if existing_cp is not None:
            return {"status": "already_seeded"}

        # 1. Demo users across all roles
        demo_users_spec = [
            ("director@ag-disinfection.kz", "Ерлан Нурланович (Директор)", "800101300333", ["DIRECTOR"]),
            ("manager@ag-disinfection.kz", "Алия Сериковна (Менеджер)", "920202400111", ["MANAGER"]),
            ("lawyer@ag-disinfection.kz", "Марат Талгатович (Юрист/Бух)", "880303300222", ["ACCOUNTANT_LAWYER"]),
            ("warehouse@ag-disinfection.kz", "Даулет Болатович (Склад)", "890505300444", ["WAREHOUSE"]),
            ("hr@ag-disinfection.kz", "Динара Кайратовна (HR)", "910707400555", ["HR"]),
        ]
        users_by_email: dict[str, User] = {admin.email: admin}
        for email, full_name, iin, role_codes in demo_users_spec:
            u = (
                await db.execute(select(User).where(User.email == email, User.deleted_at.is_(None)))
            ).scalar_one_or_none()
            if u is None:
                u = User(
                    email=email,
                    password_hash=hash_password("Demo12345!"),
                    full_name=full_name,
                    iin=iin,
                    phone="+77010000000",
                    preferred_lang="ru",
                    is_active=True,
                )
                db.add(u)
                await db.flush()
                for rc in role_codes:
                    db.add(UserRole(user_id=u.id, role_id=roles[rc].id, assigned_by=admin.id))
            users_by_email[email] = u

        manager = users_by_email["manager@ag-disinfection.kz"]
        director = users_by_email["director@ag-disinfection.kz"]
        lawyer = users_by_email["lawyer@ag-disinfection.kz"]
        warehouse_user = users_by_email["warehouse@ag-disinfection.kz"]

        # 2. HR Employees & Brigades
        today = date.today()
        emp_specs = [
            ("OFFICE", "Алия Сериковна", "920202400111", "Менеджер по продажам", manager.id),
            ("FIELD_WORKER", "Арман Жумабеков", "940315300112", "Старший дезинфектор", None),
            ("FIELD_WORKER", "Тимур Касымов", "960820300223", "Дезинфектор", None),
            ("FIELD_WORKER", "Бауыржан Оспанов", "951110300334", "Дератизатор", None),
        ]
        emps: list[Employee] = []
        for cat, fname, iin, pos, uid in emp_specs:
            emp = Employee(
                user_id=uid,
                employee_category=cat,
                full_name=fname,
                iin=iin,
                phone="+77021234567",
                position=pos,
                hire_date=today - timedelta(days=400),
                status="ACTIVE",
            )
            db.add(emp)
            emps.append(emp)
        await db.flush()

        brigade1 = Brigade(name="Бригада №1 (Астана / Центр)", leader_employee_id=emps[1].id)
        brigade2 = Brigade(name="Бригада №2 (Алматы / Юг)", leader_employee_id=emps[3].id)
        db.add_all([brigade1, brigade2])
        await db.flush()
        db.add_all(
            [
                BrigadeMember(brigade_id=brigade1.id, employee_id=emps[1].id),
                BrigadeMember(brigade_id=brigade1.id, employee_id=emps[2].id),
                BrigadeMember(brigade_id=brigade2.id, employee_id=emps[3].id),
            ]
        )

        # Medical records with traffic light statuses
        db.add_all(
            [
                EmployeeMedicalRecord(
                    employee_id=emps[1].id,
                    record_type="SANITARY_BOOK",
                    document_number="МК-2026-01",
                    issued_date=today - timedelta(days=180),
                    expiry_date=today + timedelta(days=185),
                ),
                EmployeeMedicalRecord(
                    employee_id=emps[2].id,
                    record_type="SANITARY_BOOK",
                    document_number="МК-2026-02",
                    issued_date=today - timedelta(days=345),
                    expiry_date=today + timedelta(days=20),  # CRITICAL_30D
                ),
                EmployeeMedicalRecord(
                    employee_id=emps[3].id,
                    record_type="CHEMICAL_PERMIT",
                    document_number="ДХ-2025-19",
                    issued_date=today - timedelta(days=370),
                    expiry_date=today - timedelta(days=5),  # EXPIRED
                ),
            ]
        )
        db.add(
            EmployeeLeave(
                employee_id=emps[2].id,
                leave_type="VACATION",
                start_date=today + timedelta(days=14),
                end_date=today + timedelta(days=28),
                notes="Ежегодный оплачиваемый отпуск",
                created_by=admin.id,
            )
        )

        # 3. CRM Counterparties, Contacts, Objects, Deals, Schedules
        cp1 = Counterparty(
            type="LEGAL",
            name="ТОО «МегаМолл Астана»",
            short_name="МегаМолл",
            bin_iin="160840005555",
            legal_address="г. Астана, ш. Коргалжын, 1",
            bank_name="АО «Kaspi Bank»",
            bik="CASPKZKA",
            iik="KZ12722S000012345678",
            director_name="Смагулов Н.А.",
            phone="+77172550011",
            email="office@megamall.kz",
            created_by=manager.id,
        )
        cp2 = Counterparty(
            type="LEGAL",
            name="АО «Медицинский Центр Здоровье»",
            short_name="МЦ Здоровье",
            bin_iin="150540001234",
            legal_address="г. Астана, пр. Кабанбай батыра, 15",
            bank_name="АО «Halyk Bank»",
            bik="HSBKKZKX",
            iik="KZ456010000098765432",
            director_name="Каримова Г.Б.",
            phone="+77172778899",
            email="info@zdorovie-med.kz",
            created_by=manager.id,
        )
        cp3 = Counterparty(
            type="IE",
            name="ИП «Кафе Ботаника»",
            short_name="Кафе Ботаника",
            bin_iin="890412300999",
            legal_address="г. Алматы, ул. Панфилова, 102",
            phone="+77019998877",
            email="botanica@cafe.kz",
            created_by=manager.id,
        )
        db.add_all([cp1, cp2, cp3])
        await db.flush()

        db.add_all(
            [
                CounterpartyContact(
                    counterparty_id=cp1.id,
                    full_name="Ахметов Руслан",
                    position="Главный инженер",
                    phone="+77012223344",
                    is_primary=True,
                ),
                CounterpartyContact(
                    counterparty_id=cp2.id,
                    full_name="Сапарова Айжан",
                    position="Эпидемиолог",
                    phone="+77054445566",
                    is_primary=True,
                ),
            ]
        )

        obj1 = TreatmentObject(
            counterparty_id=cp1.id,
            name="Фуд-корт и склад ТРЦ МегаМолл",
            address="г. Астана, ш. Коргалжын, 1",
            object_type="HORECA",
            area_sqm=Decimal("4500.00"),
            service_types=["DISINSECTION", "DERATIZATION"],
            frequency="MONTHLY",
            assigned_brigade_id=brigade1.id,
        )
        obj2 = TreatmentObject(
            counterparty_id=cp2.id,
            name="Хирургический корпус МЦ Здоровье",
            address="г. Астана, пр. Кабанбай батыра, 15",
            object_type="MEDICAL",
            area_sqm=Decimal("1800.00"),
            service_types=["DISINFECTION"],
            frequency="MONTHLY",
            assigned_brigade_id=brigade1.id,
        )
        obj3 = TreatmentObject(
            counterparty_id=cp3.id,
            name="Кухня и зал ИП Кафе Ботаника",
            address="г. Алматы, ул. Панфилова, 102",
            object_type="HORECA",
            area_sqm=Decimal("320.00"),
            service_types=["DISINSECTION", "DERATIZATION"],
            frequency="QUARTERLY",
            assigned_brigade_id=brigade2.id,
        )
        db.add_all([obj1, obj2, obj3])
        await db.flush()

        deal1 = Deal(
            deal_number=await next_sequence_number(db, scope="deal", prefix="AG"),
            title="Годовое обслуживание ТРЦ МегаМолл",
            counterparty_id=cp1.id,
            manager_id=manager.id,
            stage="IN_PROGRESS",
            budget_kzt=Decimal("2400000.00"),
            lead_source="Повторный клиент",
            expected_close_date=today + timedelta(days=15),
        )
        deal2 = Deal(
            deal_number=await next_sequence_number(db, scope="deal", prefix="AG"),
            title="Дезинфекция МЦ Здоровье (Q4)",
            counterparty_id=cp2.id,
            manager_id=manager.id,
            stage="CONTRACT_REVIEW",
            budget_kzt=Decimal("950000.00"),
            lead_source="Тендер",
            expected_close_date=today + timedelta(days=7),
        )
        deal3 = Deal(
            deal_number=await next_sequence_number(db, scope="deal", prefix="AG"),
            title="Разовая дезинсекция Кафе Ботаника",
            counterparty_id=cp3.id,
            manager_id=manager.id,
            stage="CALCULATION_KP",
            budget_kzt=Decimal("180000.00"),
            lead_source="Входящий звонок",
            expected_close_date=today + timedelta(days=5),
        )
        deal4 = Deal(
            deal_number=await next_sequence_number(db, scope="deal", prefix="AG"),
            title="Закрытый объект (с подписанным АВР)",
            counterparty_id=cp1.id,
            manager_id=manager.id,
            stage="COMPLETED_AVR",
            budget_kzt=Decimal("450000.00"),
            lead_source="Сайт",
        )
        db.add_all([deal1, deal2, deal3, deal4])
        await db.flush()

        db.add_all(
            [
                DealObject(deal_id=deal1.id, object_id=obj1.id),
                DealObject(deal_id=deal2.id, object_id=obj2.id),
                DealObject(deal_id=deal3.id, object_id=obj3.id),
                DealStageHistory(deal_id=deal1.id, from_stage=None, to_stage="NEW", changed_by=manager.id),
                DealStageHistory(deal_id=deal1.id, from_stage="NEW", to_stage="IN_PROGRESS", changed_by=manager.id),
            ]
        )

        sched1 = TreatmentSchedule(
            deal_id=deal1.id,
            object_id=obj1.id,
            brigade_id=brigade1.id,
            planned_date=today + timedelta(days=2),
            status="PLANNED",
            notes="Плановая ночная обработка фуд-корта",
            created_by=manager.id,
        )
        sched2 = TreatmentSchedule(
            deal_id=deal1.id,
            object_id=obj1.id,
            brigade_id=brigade1.id,
            planned_date=today - timedelta(days=10),
            completed_at=datetime.now(UTC) - timedelta(days=10),
            status="COMPLETED",
            notes="Ноябрьская обработка выполнена в срок",
            created_by=manager.id,
        )
        db.add_all([sched1, sched2])

        # 4. Documents, PDFs, Approval Steps, and Signed AVR
        storage = get_storage()
        tpl_contract = (
            await db.execute(select(DocumentTemplate).where(DocumentTemplate.code == "CONTRACT_DEFAULT"))
        ).scalar_one()
        tpl_avr = (
            await db.execute(select(DocumentTemplate).where(DocumentTemplate.code == "AVR_DEFAULT"))
        ).scalar_one()

        # Doc 1: IN_APPROVAL contract
        doc1_num = await next_sequence_number(db, scope="doc:CONTRACT", prefix="ДГ")
        doc1_pdf = html_to_pdf_bytes(
            render_html(
                tpl_contract.html_template,
                {
                    "company_name": settings.COMPANY_NAME,
                    "company_bin": settings.COMPANY_BIN,
                    "doc_number": doc1_num,
                    "title": "Договор на дезинфекцию МЦ Здоровье",
                    "counterparty_name": cp2.name,
                    "counterparty_bin": cp2.bin_iin,
                    "counterparty_address": cp2.legal_address or "",
                    "counterparty_bank": cp2.bank_name or "",
                    "counterparty_bik": cp2.bik or "",
                    "counterparty_iik": cp2.iik or "",
                    "amount_kzt": "950 000.00",
                    "issue_date": today.isoformat(),
                    "valid_from": today.isoformat(),
                    "valid_until": (today + timedelta(days=365)).isoformat(),
                },
            )
        )
        doc1 = Document(
            doc_number=doc1_num,
            doc_type="CONTRACT",
            title="Договор на дезинфекцию МЦ Здоровье",
            counterparty_id=cp2.id,
            deal_id=deal2.id,
            object_id=obj2.id,
            template_id=tpl_contract.id,
            status="IN_APPROVAL",
            amount_kzt=Decimal("950000.00"),
            issue_date=today,
            valid_from=today,
            valid_until=today + timedelta(days=365),
            verify_hash=secrets.token_hex(24),
            created_by=manager.id,
        )
        db.add(doc1)
        await db.flush()
        await storage.put_bytes(f"documents/{doc1.id}/v1.pdf", doc1_pdf, "application/pdf")
        ver1 = DocumentVersion(
            document_id=doc1.id,
            version_number=1,
            source_s3_key=f"documents/{doc1.id}/v1.pdf",
            sha256_hash=sha256_hex(doc1_pdf),
            file_size_bytes=len(doc1_pdf),
            comment="Первичная редакция",
            created_by=manager.id,
        )
        db.add(ver1)
        await db.flush()
        doc1.current_version_id = ver1.id
        db.add_all(
            [
                ApprovalStep(
                    document_id=doc1.id,
                    version_id=ver1.id,
                    step_order=1,
                    approver_role_code="ACCOUNTANT_LAWYER",
                    status="PENDING",
                ),
                ApprovalStep(
                    document_id=doc1.id,
                    version_id=ver1.id,
                    step_order=2,
                    approver_role_code="DIRECTOR",
                    status="PENDING",
                ),
            ]
        )

        # Doc 2: APPROVED_FOR_SIGN contract (expiring in 10 days for dashboard alert!)
        doc2_num = await next_sequence_number(db, scope="doc:CONTRACT", prefix="ДГ")
        doc2_pdf = html_to_pdf_bytes(
            render_html(
                tpl_contract.html_template,
                {
                    "company_name": settings.COMPANY_NAME,
                    "company_bin": settings.COMPANY_BIN,
                    "doc_number": doc2_num,
                    "title": "Договор на дератизацию ТРЦ МегаМолл",
                    "counterparty_name": cp1.name,
                    "counterparty_bin": cp1.bin_iin,
                    "counterparty_address": cp1.legal_address or "",
                    "counterparty_bank": cp1.bank_name or "",
                    "counterparty_bik": cp1.bik or "",
                    "counterparty_iik": cp1.iik or "",
                    "amount_kzt": "2 400 000.00",
                    "issue_date": (today - timedelta(days=355)).isoformat(),
                    "valid_from": (today - timedelta(days=355)).isoformat(),
                    "valid_until": (today + timedelta(days=10)).isoformat(),
                },
            )
        )
        doc2 = Document(
            doc_number=doc2_num,
            doc_type="CONTRACT",
            title="Договор на дератизацию ТРЦ МегаМолл",
            counterparty_id=cp1.id,
            deal_id=deal1.id,
            object_id=obj1.id,
            template_id=tpl_contract.id,
            status="APPROVED_FOR_SIGN",
            amount_kzt=Decimal("2400000.00"),
            issue_date=today - timedelta(days=355),
            valid_from=today - timedelta(days=355),
            valid_until=today + timedelta(days=10),  # Triggers <=14d dashboard alert
            verify_hash=secrets.token_hex(24),
            created_by=manager.id,
        )
        db.add(doc2)
        await db.flush()
        await storage.put_bytes(f"documents/{doc2.id}/v1.pdf", doc2_pdf, "application/pdf")
        ver2 = DocumentVersion(
            document_id=doc2.id,
            version_number=1,
            source_s3_key=f"documents/{doc2.id}/v1.pdf",
            sha256_hash=sha256_hex(doc2_pdf),
            file_size_bytes=len(doc2_pdf),
            comment="Согласовано к подписанию",
            created_by=manager.id,
        )
        db.add(ver2)
        await db.flush()
        doc2.current_version_id = ver2.id

        # Doc 3: SIGNED AVR with stamped PDF & QR verify hash
        doc3_num = await next_sequence_number(db, scope="doc:AVR", prefix="АВР")
        doc3_pdf = html_to_pdf_bytes(
            render_html(
                tpl_avr.html_template,
                {
                    "company_name": settings.COMPANY_NAME,
                    "company_bin": settings.COMPANY_BIN,
                    "doc_number": doc3_num,
                    "title": "АВР за ноябрь — ТРЦ МегаМолл",
                    "counterparty_name": cp1.name,
                    "counterparty_bin": cp1.bin_iin,
                    "counterparty_address": cp1.legal_address or "",
                    "amount_kzt": "450 000.00",
                    "issue_date": (today - timedelta(days=3)).isoformat(),
                },
            )
        )
        doc3_hash = secrets.token_hex(24)
        doc3 = Document(
            doc_number=doc3_num,
            doc_type="AVR",
            title="АВР за ноябрь — ТРЦ МегаМолл",
            counterparty_id=cp1.id,
            deal_id=deal4.id,
            object_id=obj1.id,
            template_id=tpl_avr.id,
            status="SIGNED",
            amount_kzt=Decimal("450000.00"),
            issue_date=today - timedelta(days=3),
            verify_hash=doc3_hash,
            created_by=manager.id,
        )
        db.add(doc3)
        await db.flush()
        signed_now = datetime.now(UTC) - timedelta(days=2)
        stamped_pdf = stamp_pdf_with_eds(
            doc3_pdf,
            verify_url=f"{settings.PUBLIC_BASE_URL.rstrip('/')}/verify/{doc3_hash}",
            doc_number=doc3_num,
            signers=[
                StampSignerInfo("Ерлан Нурланович", settings.COMPANY_BIN, "DIR-DEMO-001", signed_now, "GOOD"),
                StampSignerInfo("Смагулов Н.А.", cp1.bin_iin, "CP-DEMO-002", signed_now, "GOOD"),
            ],
        )
        await storage.put_bytes(f"documents/{doc3.id}/v1.pdf", doc3_pdf, "application/pdf")
        await storage.put_bytes(f"documents/{doc3.id}/v1_stamped.pdf", stamped_pdf, "application/pdf")
        await storage.put_bytes(f"signatures/{doc3.id}/demo1.cms", base64.b64encode(b"DEMO_CMS_1"), "application/pkcs7-signature")
        ver3 = DocumentVersion(
            document_id=doc3.id,
            version_number=1,
            source_s3_key=f"documents/{doc3.id}/v1.pdf",
            stamped_s3_key=f"documents/{doc3.id}/v1_stamped.pdf",
            sha256_hash=sha256_hex(doc3_pdf),
            file_size_bytes=len(doc3_pdf),
            comment="Подписано обеими сторонами",
            created_by=manager.id,
        )
        db.add(ver3)
        await db.flush()
        doc3.current_version_id = ver3.id
        db.add_all(
            [
                EdsSignature(
                    document_id=doc3.id,
                    version_id=ver3.id,
                    signer_type="INTERNAL_USER",
                    signature_format="CMS",
                    signature_s3_key=f"signatures/{doc3.id}/demo1.cms",
                    cert_subject_cn="Ерлан Нурланович",
                    cert_iin="800101300333",
                    cert_bin=settings.COMPANY_BIN,
                    cert_serial_number="DIR-DEMO-001",
                    ocsp_status="GOOD",
                    tsp_timestamp=signed_now,
                    ncanode_raw_response={"valid": True, "demo": True},
                    signed_at=signed_now,
                ),
                EdsSignature(
                    document_id=doc3.id,
                    version_id=ver3.id,
                    signer_type="COUNTERPARTY",
                    signature_format="CMS",
                    signature_s3_key=f"signatures/{doc3.id}/demo1.cms",
                    cert_subject_cn="Смагулов Н.А.",
                    cert_iin="790202300888",
                    cert_bin=cp1.bin_iin,
                    cert_serial_number="CP-DEMO-002",
                    ocsp_status="GOOD",
                    tsp_timestamp=signed_now,
                    ncanode_raw_response={"valid": True, "demo": True},
                    signed_at=signed_now,
                ),
            ]
        )

        # 5. Billing: Invoices & Payments
        inv1 = Invoice(
            invoice_number=await next_sequence_number(db, scope="invoice", prefix="INV"),
            counterparty_id=cp1.id,
            deal_id=deal4.id,
            avr_doc_id=doc3.id,
            issue_date=today - timedelta(days=5),
            due_date=today + timedelta(days=5),
            amount_kzt=Decimal("450000.00"),
            paid_amount_kzt=Decimal("450000.00"),
            payment_status="PAID",
            created_by=manager.id,
        )
        inv2 = Invoice(
            invoice_number=await next_sequence_number(db, scope="invoice", prefix="INV"),
            counterparty_id=cp1.id,
            deal_id=deal1.id,
            issue_date=today - timedelta(days=12),
            due_date=today - timedelta(days=2),
            amount_kzt=Decimal("600000.00"),
            paid_amount_kzt=Decimal("250000.00"),
            payment_status="PARTIALLY_PAID",
            created_by=manager.id,
        )
        inv3 = Invoice(
            invoice_number=await next_sequence_number(db, scope="invoice", prefix="INV"),
            counterparty_id=cp2.id,
            deal_id=deal2.id,
            issue_date=today - timedelta(days=1),
            due_date=today + timedelta(days=10),
            amount_kzt=Decimal("300000.00"),
            paid_amount_kzt=Decimal("0.00"),
            payment_status="UNPAID",
            created_by=manager.id,
        )
        db.add_all([inv1, inv2, inv3])
        await db.flush()
        db.add_all(
            [
                Payment(
                    invoice_id=inv1.id,
                    payment_date=today - timedelta(days=1),
                    amount_kzt=Decimal("450000.00"),
                    reference_number="ПП-881",
                    source="1C_SYNC",
                ),
                Payment(
                    invoice_id=inv2.id,
                    payment_date=today - timedelta(days=4),
                    amount_kzt=Decimal("250000.00"),
                    reference_number="ПП-874",
                    source="MANUAL",
                ),
            ]
        )

        # 6. Tasks & Checklists
        t1 = Task(
            title="Проверить продление договора с ТРЦ МегаМолл",
            description="Согласовать тарифы на новый год до истечения текущего договора.",
            priority="URGENT",
            status="IN_PROGRESS",
            assignee_id=manager.id,
            creator_id=director.id,
            due_at=datetime.now(UTC) - timedelta(hours=5),  # Overdue for dashboard KPI
            counterparty_id=cp1.id,
            deal_id=deal1.id,
        )
        t2 = Task(
            title="Подготовить СГР и лицензии для тендера МЦ Здоровье",
            priority="HIGH",
            status="TODO",
            assignee_id=lawyer.id,
            creator_id=manager.id,
            due_at=datetime.now(UTC) + timedelta(days=2),
            counterparty_id=cp2.id,
            deal_id=deal2.id,
        )
        db.add_all([t1, t2])
        await db.flush()
        db.add_all(
            [
                TaskChecklistItem(task_id=t1.id, title="Сверить акты за Q4", is_done=True, sort_order=1),
                TaskChecklistItem(task_id=t1.id, title="Отправить доп. соглашение на ЭЦП", is_done=False, sort_order=2),
            ]
        )

        # 7. Warehouse: Nomenclature, Batches (OK / 60d / 30d / Expired), Movements, Purchase Requests
        n1 = Nomenclature(
            sku="CHEM-ALFA-5L",
            name="Дезинфектант «Альфа-Хлор» (канистра 5 л)",
            category="DISINFECTANT",
            base_unit="мл",
            pack_unit="канистра",
            pack_to_base_ratio=Decimal("5000"),
            min_stock_base=Decimal("10000"),
            default_norm_per_sqm=Decimal("12"),
        )
        n2 = Nomenclature(
            sku="ROD-BROMA-1KG",
            name="Родентицид «Бромадиолон» (ведро 1 кг)",
            category="RODENTICIDE",
            base_unit="г",
            pack_unit="ведро",
            pack_to_base_ratio=Decimal("1000"),
            min_stock_base=Decimal("3000"),
            default_norm_per_sqm=Decimal("5"),
        )
        n3 = Nomenclature(
            sku="PPE-3M-FFP3",
            name="Респиратор защитный 3M FFP3",
            category="PPE",
            base_unit="шт",
            pack_unit="упаковка",
            pack_to_base_ratio=Decimal("10"),
            min_stock_base=Decimal("20"),
        )
        db.add_all([n1, n2, n3])
        await db.flush()

        b1 = WarehouseBatch(
            nomenclature_id=n1.id,
            batch_number="ALF-2026-01",
            manufactured_date=today - timedelta(days=90),
            expiry_date=today + timedelta(days=22),  # CRITICAL_30D
            initial_qty_base=Decimal("15000"),
            current_qty_base=Decimal("8500"),
            unit_cost_kzt=Decimal("18500"),
            created_by=warehouse_user.id,
        )
        b2 = WarehouseBatch(
            nomenclature_id=n1.id,
            batch_number="ALF-2026-09",
            manufactured_date=today - timedelta(days=20),
            expiry_date=today + timedelta(days=280),  # OK
            initial_qty_base=Decimal("25000"),
            current_qty_base=Decimal("25000"),
            unit_cost_kzt=Decimal("19000"),
            created_by=warehouse_user.id,
        )
        b3 = WarehouseBatch(
            nomenclature_id=n2.id,
            batch_number="BRO-2025-11",
            manufactured_date=today - timedelta(days=320),
            expiry_date=today + timedelta(days=45),  # WARNING_60D
            initial_qty_base=Decimal("5000"),
            current_qty_base=Decimal("2000"),  # Below min_stock 3000!
            unit_cost_kzt=Decimal("9500"),
            created_by=warehouse_user.id,
        )
        b4 = WarehouseBatch(
            nomenclature_id=n3.id,
            batch_number="PPE-2026-04",
            expiry_date=today + timedelta(days=500),
            initial_qty_base=Decimal("40"),
            current_qty_base=Decimal("30"),
            unit_cost_kzt=Decimal("12000"),
            created_by=warehouse_user.id,
        )
        db.add_all([b1, b2, b3, b4])
        await db.flush()

        db.add_all(
            [
                StockMovement(
                    movement_type="RECEIPT",
                    nomenclature_id=n1.id,
                    batch_id=b1.id,
                    qty_base=Decimal("15000"),
                    comment="Начальный остаток (3 канистры)",
                    created_by=warehouse_user.id,
                ),
                StockMovement(
                    movement_type="ISSUE_TO_BRIGADE",
                    nomenclature_id=n1.id,
                    batch_id=b1.id,
                    qty_base=Decimal("-6500"),
                    brigade_id=brigade1.id,
                    employee_id=emps[1].id,
                    comment="Выдача бригаде №1 на обработку ТРЦ МегаМолл",
                    created_by=warehouse_user.id,
                ),
                StockMovement(
                    movement_type="WRITE_OFF_TREATMENT",
                    nomenclature_id=n2.id,
                    batch_id=b3.id,
                    qty_base=Decimal("-3000"),
                    treatment_schedule_id=sched2.id,
                    comment="Списание FEFO по выполненной обработке",
                    created_by=warehouse_user.id,
                ),
            ]
        )

        pr = PurchaseRequest(
            request_number=await next_sequence_number(db, scope="purchase_request", prefix="PR"),
            status="ON_APPROVAL",
            total_budget_kzt=Decimal("47500.00"),
            trigger_type="AUTO_MIN_STOCK",
            justification="Автосигнал: остаток родентицида «Бромадиолон» (2000 г) ниже неснижаемого минимума (3000 г)",
            created_by=warehouse_user.id,
        )
        db.add(pr)
        await db.flush()
        db.add(
            PurchaseRequestItem(
                purchase_request_id=pr.id,
                nomenclature_id=n2.id,
                qty_base=Decimal("5000"),
                estimated_price_kzt=Decimal("47500.00"),
            )
        )

        # 8. Sample 1C Sync Logs & Notifications
        db.add_all(
            [
                SyncLog(
                    direction="1C_TO_CRM",
                    entity_type="counterparty",
                    records_total=3,
                    records_success=3,
                    records_failed=0,
                    status="SUCCESS",
                    finished_at=datetime.now(UTC) - timedelta(hours=2),
                    error_details=[],
                ),
                SyncLog(
                    direction="1C_TO_CRM",
                    entity_type="payment",
                    records_total=2,
                    records_success=2,
                    records_failed=0,
                    status="SUCCESS",
                    finished_at=datetime.now(UTC) - timedelta(minutes=30),
                    error_details=[],
                ),
            ]
        )

        db.add(
            Notification(
                user_id=admin.id,
                channel="IN_APP",
                category="CONTRACT_EXPIRY",
                title="Истекает срок договора ДГ-2026-0002",
                body="Договор с ТОО «МегаМолл Астана» истекает через 10 дней.",
                entity_type="document",
                entity_id=doc2.id,
            )
        )

        await record_audit(
            db,
            action="DEMO_DATA_SEEDED",
            entity_type="system",
            entity_id="demo_seed",
            user_id=admin.id,
            actor_type="SYSTEM",
            details={"counterparties": 3, "deals": 4, "documents": 3, "invoices": 3},
        )
        await db.commit()
        return {"status": "seeded", "verify_hash": doc3_hash}


if __name__ == "__main__":
    result = asyncio.run(seed_demo_data())
    print(result)
