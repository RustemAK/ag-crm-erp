from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    PUBLIC_BASE_URL: str = "http://localhost:3000"
    COMPANY_BIN: str = "121040010658"
    COMPANY_NAME: str = "ТОО «AG DISINFECTION SERVICES»"
    TZ: str = "Asia/Almaty"

    DATABASE_URL: str = "sqlite+aiosqlite:///./crm_dev.db"
    REDIS_URL: str = "redis://localhost:6379/0"

    JWT_SECRET_KEY: str = "dev-secret-key-change-in-production-min-32-chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TTL_MINUTES: int = 1440
    JWT_REFRESH_TTL_DAYS: int = 7
    SESSION_IDLE_TIMEOUT_MINUTES: int = 1440
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"

    MINIO_ENDPOINT: str = "http://minio:9000"
    MINIO_ROOT_USER: str = "ag_minio_admin"
    MINIO_ROOT_PASSWORD: str = "CHANGE_ME_STRONG_MINIO_PASSWORD"
    MINIO_BUCKET_DOCS: str = "ag-documents"

    NCANODE_URL: str = "http://ncanode:14579"
    SIGEX_API_BASE_URL: str = "https://sigex.kz/api"
    SIGEX_API_TOKEN: str = ""
    EXTERNAL_SIGN_LINK_TTL_HOURS: int = 72

    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_WEBHOOK_SECRET: str = ""
    ONEC_SYNC_API_KEY: str = ""

    AI_ENABLED: bool = True
    LLM_MODEL: str = "openai/gpt-6-luna"
    OPENROUTER_API_KEY: str = ""

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.PUBLIC_BASE_URL and self.PUBLIC_BASE_URL not in origins:
            origins.append(self.PUBLIC_BASE_URL)
        return origins

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

    @property
    def is_dev_or_test(self) -> bool:
        return self.APP_ENV.lower() in {"development", "test"}

    def validate_production_security(self) -> None:
        if not self.is_production:
            return
        errors: list[str] = []
        if (
            not self.JWT_SECRET_KEY
            or len(self.JWT_SECRET_KEY) < 32
            or "dev-secret-key" in self.JWT_SECRET_KEY
            or "CHANGE_ME" in self.JWT_SECRET_KEY
        ):
            errors.append("JWT_SECRET_KEY must be a strong secret (>= 32 chars) in production")
        if (
            not self.ONEC_SYNC_API_KEY
            or self.ONEC_SYNC_API_KEY == "dev-1c-key"
            or "CHANGE_ME" in self.ONEC_SYNC_API_KEY
        ):
            errors.append("ONEC_SYNC_API_KEY must be configured with a non-default secret in production")
        if not self.MINIO_ROOT_PASSWORD or "CHANGE_ME" in self.MINIO_ROOT_PASSWORD:
            errors.append("MINIO_ROOT_PASSWORD must be changed from default in production")
        if self.MINIO_ENDPOINT.startswith("local://"):
            errors.append("MINIO_ENDPOINT cannot use local:// fallback in production")
        if self.REDIS_URL.startswith("memory://"):
            errors.append("REDIS_URL cannot use memory:// fallback in production")
        if self.DATABASE_URL.startswith("sqlite"):
            errors.append("DATABASE_URL cannot use SQLite in production")
        if self.TELEGRAM_BOT_TOKEN and not self.TELEGRAM_BOT_TOKEN.startswith("CHANGE_ME"):
            if not self.TELEGRAM_WEBHOOK_SECRET or "CHANGE_ME" in self.TELEGRAM_WEBHOOK_SECRET:
                errors.append(
                    "TELEGRAM_WEBHOOK_SECRET must be configured when TELEGRAM_BOT_TOKEN is set"
                )
        if self.AI_ENABLED and (
            not self.OPENROUTER_API_KEY or "CHANGE_ME" in self.OPENROUTER_API_KEY
        ):
            errors.append("OPENROUTER_API_KEY must be configured when AI_ENABLED=true in production")
        if errors:
            raise RuntimeError("Invalid production configuration: " + "; ".join(errors))


settings = Settings()
