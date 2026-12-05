from pathlib import Path
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_PATH,
        env_file_encoding="utf-8",
        extra="ignore"
    )

    DATABASE_URL: str
    SECRET_KEY: SecretStr
    ALGORITHM: str = 'HS256'
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    TELEGRAM_BOT_TOKEN: str | None = None
    TELEGRAM_ADMIN_CHAT_ID: str | None = None
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "console"
    UPSTASH_REDIS_URL: str | None = None
    RATE_LIMIT_ENABLED: bool = True
    CHAT_RATE_LIMIT_AUTH: str = "30/minute"
    CHAT_RATE_LIMIT_ANON: str = "10/minute"
    # Vector Store (Neon pgvector)
    VECTOR_COLLECTION_NAME: str = "ethiopia"

    # Comma-separated list of allowed CORS origins
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,http://localhost"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS_ORIGINS into a clean list of allowed origins."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()       # type: ignore[call-arg]