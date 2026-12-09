from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict # type: ignore

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET_KEY: str

    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Optional AI / ML service settings (falls back to built-in scoring if unset)
    AI_PROVIDER: str = "LOCAL_FALLBACK"
    AI_SERVICE_URL: str | None = None
    AI_SERVICE_API_KEY: str | None = None
    AI_MODEL_NAME: str = "hireiq-evaluator-v1"
    AI_TIMEOUT_SECONDS: float = 20.0
    OPENAI_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    # Optional SMTP settings for notification emails
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_USE_TLS: bool = True
    FRONTEND_BASE_URL: str = "https://paralyses-subfloor-overdraft.ngrok-free.dev"

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()

