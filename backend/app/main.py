from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import models_registry  # noqa: F401
from app.core.config import settings
from app.core.database import Base, engine
from app.core.seed import run_seed
from app.modules.ai.router import router as ai_router
from app.modules.ai.service import close_openrouter_client
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import auth_router, users_router
from app.modules.billing.router import router as billing_router
from app.modules.crm.router import router as crm_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.documents.router import router as documents_router
from app.modules.eds.router import router as eds_router
from app.modules.hr.router import router as hr_router
from app.modules.notifications.router import router as notifications_router
from app.modules.sync_1c.router import router as sync_1c_router
from app.modules.tasks.router import router as tasks_router
from app.modules.warehouse.router import router as warehouse_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_security()
    # In local dev with SQLite, auto-create tables and seed RBAC + default admin
    if settings.DATABASE_URL.startswith("sqlite"):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await run_seed()
    yield
    await close_openrouter_client()
    await engine.dispose()


app = FastAPI(
    title="AG DISINFECTION SERVICES CRM/ERP API",
    version="0.1.0",
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None if settings.is_production else "/api/redoc",
    openapi_url=None if settings.is_production else "/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health", tags=["system"])
async def healthcheck() -> dict[str, str]:
    return {
        "status": "ok",
        "company": settings.COMPANY_NAME,
        "env": settings.APP_ENV,
    }


app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(crm_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(eds_router, prefix="/api/v1")
app.include_router(billing_router, prefix="/api/v1")
app.include_router(tasks_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(warehouse_router, prefix="/api/v1")
app.include_router(hr_router, prefix="/api/v1")
app.include_router(sync_1c_router, prefix="/api/v1")
app.include_router(ai_router, prefix="/api/v1")
