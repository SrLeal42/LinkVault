import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PUBLIC_SHOWCASE_SLUG_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Ambiente e Aplicação
    app_name: str = "LinkVault API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    enable_docs: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Banco de Dados
    database_url: str = Field(
        default="postgresql+psycopg://linkvault:linkvault_dev@localhost:5432/linkvault"
    )

    # Segurança & Argon2id (OWASP mínimo: m=19 MiB -> 19456 KiB, t=2, p=1)
    argon2_memory_cost: int = 19456
    argon2_time_cost: int = 2
    argon2_parallelism: int = 1
    password_min_length: int = 12
    password_max_length: int = 128

    # Sessões (em segundos)
    session_idle_ttl_seconds: int = 60 * 60 * 24 * 7  # 7 dias
    session_absolute_ttl_seconds: int = 60 * 60 * 24 * 30  # 30 dias
    session_touch_interval_seconds: int = 60 * 5  # 5 minutos (throttle de escrita)

    # Origens confiáveis para validação de Origin/Referer (CSRF)
    allowed_origins: list[str] = ["http://localhost:5173"]

    # Rate Limiting (PostgreSQL) & Proxy Confiável
    trusted_proxy_count: int = 1
    rate_limit_login_email_max_attempts: int = 5
    rate_limit_login_ip_max_attempts: int = 20
    rate_limit_login_window_seconds: int = 60 * 15  # 15 minutos
    rate_limit_register_ip_max_attempts: int = 5
    rate_limit_register_window_seconds: int = 60 * 60  # 1 hora
    rate_limit_demo_ip_max_attempts: int = 10
    rate_limit_demo_window_seconds: int = 60 * 60  # 1 hora
    rate_limit_retention_seconds: int = 60 * 60 * 24  # 24 horas para expurgo oportunista

    # Modo de demonstração
    demo_mode: bool = True
    demo_ttl_hours: int = 24

    # Seed da coleção pública de exemplo (produção / demonstração)
    seed_public_showcase: bool = True
    public_showcase_slug: str = "arquitetura-web"
    public_showcase_owner_email: str = "curadoria@linkvault.local"
    public_showcase_owner_name: str = "LinkVault"

    @field_validator("public_showcase_slug")
    @classmethod
    def _validate_public_showcase_slug(cls, value: str) -> str:
        cleaned = value.strip()
        if not PUBLIC_SHOWCASE_SLUG_PATTERN.fullmatch(cleaned):
            raise ValueError(
                "PUBLIC_SHOWCASE_SLUG deve conter entre 1 e 64 caracteres URL-safe "
                "(letras, números, hífen ou underscore)."
            )
        return cleaned

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def show_docs(self) -> bool:
        return self.enable_docs and not self.is_production

    @property
    def should_seed_public_showcase_on_startup(self) -> bool:
        return self.seed_public_showcase and self.environment != "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()
