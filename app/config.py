from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = "development"
    app_name: str = "PaySplit"
    app_version: str = "1.0.0"
    secret_key: str = "insecure-dev-secret-change-in-production"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    admin_secret_key: str = "insecure-admin-secret-change-in-production"

    # Database
    database_url: str = "postgresql+asyncpg://paysplit:paysplit@localhost:5432/paysplit"
    database_url_sync: str = "postgresql+psycopg://paysplit:paysplit@localhost:5432/paysplit"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Dojah KYC
    dojah_app_id: str = ""
    dojah_api_key: str = ""
    dojah_base_url: str = "https://sandbox.dojah.io"
    dojah_webhook_secret: str = ""

    # Paystack
    paystack_secret_key: str = ""
    paystack_public_key: str = ""
    paystack_base_url: str = "https://api.paystack.co"
    paystack_webhook_secret: str = ""

    # Email
    resend_api_key: str = ""
    email_from: str = "noreply@paysplit.app"
    email_from_name: str = "PaySplit"

    # Frontend
    frontend_url: str = "http://localhost:3000"

    # Use mock providers even outside testing (for local dev without sandbox keys)
    use_mock_providers: bool = False

    # Sentry
    sentry_dsn: str = ""

    # Scheduler
    scheduler_timezone: str = "Africa/Lagos"

    # Rate limiting
    rate_limit_auth_per_minute: int = 5
    rate_limit_general_per_minute: int = 60

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_testing(self) -> bool:
        return self.app_env == "testing"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
