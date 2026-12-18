"""Fail-Fast application configuration using Pydantic Settings v2."""

from __future__ import annotations

from functools import lru_cache
from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


INSECURE_DEV_JWT_SECRETS = {
    "dev-insecure-jwt-secret-change-me-32bytes-min!",
    "change-me-in-production-32-bytes-minimum",
    "secret",
}

INSECURE_DEV_FERNET_KEYS = {
    "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
}

INSECURE_DEV_DB_PASSWORDS = {
    "postgres",
    "password",
    "admin",
    "123456",
}


class Settings(BaseSettings):
    """Cau hinh trung tam cua VLE-Tool voi kiem chung Fail-Fast khi khoi dong."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    app_env: str = Field(default="development")
    app_name: str = Field(default="VLE-Tool")

    # Database & Redis
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@postgres:5432/vle_tool"
    )
    postgres_password: str = Field(default="postgres")
    redis_url: str = Field(default="redis://redis:6379/0")

    # JWT & VLE Session Vault
    jwt_secret: str = Field(
        default="dev-insecure-jwt-secret-change-me-32bytes-min!"
    )
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=240, ge=5, le=10080)

    vle_session_enc_key: str = Field(
        default="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    )
    vle_session_ttl_seconds: int = Field(default=1800, ge=60, le=86400)

    # Crawler & SSRF Allowlist
    vle_allowed_host: str = Field(default="vle.hcmue.edu.vn")
    vle_extra_media_hosts: str = Field(default="")
    vle_ssl_verify: bool = Field(default=False)
    vle_rate_limit_rps: float = Field(default=2.0, gt=0.0, le=10.0)
    vle_rate_limit_burst: int = Field(default=4, ge=1, le=20)

    # Media & Asset Limits
    asset_root: str = Field(default="/app/assets_data")
    tmp_download_dir: str = Field(default="/app/tmp_downloads")
    max_file_size_mb: int = Field(default=50, ge=1, le=500)
    max_video_size_mb: int = Field(default=200, ge=5, le=2000)
    max_video_duration_min: int = Field(default=90, ge=1, le=360)
    max_image_pixels: int = Field(default=50_000_000, ge=1_000_000)

    # AI / Multimodal Defaults
    default_llm_provider: str = Field(default="none")
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")
    openai_api_key: str = Field(default="")
    openai_base_url: str = Field(default="https://api.openai.com/v1")
    openai_model: str = Field(default="gpt-4o-mini")
    ollama_base_url: str = Field(default="http://ollama:11434")
    ollama_model: str = Field(default="qwen2.5:7b")
    ollama_vision_model: str = Field(default="qwen2.5vl:7b")

    asr_engine: str = Field(default="faster_whisper")
    whisper_model_size: str = Field(default="medium")
    ocr_engine: str = Field(default="paddleocr")
    default_pdf_engine: str = Field(default="pymupdf")
    default_infographic_embed: str = Field(default="relative_zip")

    @field_validator("app_env")
    @classmethod
    def validate_app_env(cls, v: str) -> str:
        normalized = v.strip().lower()
        if normalized not in {"development", "testing", "staging", "production"}:
            raise ValueError(f"APP_ENV khong hop le: {v!r}")
        return normalized

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret_length(cls, v: str) -> str:
        if len(v.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET bat buoc dai toi thieu 32 bytes (RFC 7518).")
        return v

    @field_validator("vle_session_enc_key")
    @classmethod
    def validate_fernet_key(cls, v: str) -> str:
        try:
            Fernet(v.encode("utf-8"))
        except Exception as exc:
            raise ValueError(
                "VLE_SESSION_ENC_KEY phai la khoa Fernet 32-byte URL-safe base64 hop le."
            ) from exc
        return v

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            if self.jwt_secret in INSECURE_DEV_JWT_SECRETS:
                raise ValueError(
                    "Khong duoc phep dung JWT_SECRET mac dinh khi APP_ENV=production."
                )
            if self.vle_session_enc_key in INSECURE_DEV_FERNET_KEYS:
                raise ValueError(
                    "Khong duoc phep dung VLE_SESSION_ENC_KEY mac dinh khi APP_ENV=production."
                )
            if self.postgres_password in INSECURE_DEV_DB_PASSWORDS:
                raise ValueError(
                    "Khong duoc phep dung POSTGRES_PASSWORD mac dinh yeu khi APP_ENV=production."
                )
        return self

    @property
    def allowed_media_hosts(self) -> set[str]:
        hosts = {self.vle_allowed_host.strip().lower()}
        for item in self.vle_extra_media_hosts.split(","):
            cleaned = item.strip().lower()
            if cleaned:
                hosts.add(cleaned)
        return hosts


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Tra ve singleton Settings (tu dong Fail-Fast ngay lan goi dau tien)."""
    return Settings()
