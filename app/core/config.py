"""Application configuration utilities."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import BaseSettings, Field


class Settings(BaseSettings):
    """Central application settings loaded from environment variables."""

    app_name: str = "Commute Analytics"
    api_prefix: str = "/api"
    api_version: str = "v1"
    debug: bool = Field(default=False, env="DEBUG")

    postgres_user: str = Field(default="commute", env="POSTGRES_USER")
    postgres_password: str = Field(default="commute", env="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="commute", env="POSTGRES_DB")
    postgres_host: str = Field(default="localhost", env="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, env="POSTGRES_PORT")

    cors_origins: List[str] = Field(default_factory=lambda: ["http://localhost:8501", "http://localhost:3000"], env="CORS_ORIGINS")

    class Config:
        env_file = Path(__file__).resolve().parents[2] / ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

    @property
    def database_url(self) -> str:
        """Construct the SQLAlchemy database URL."""

        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached instance of :class:`Settings`."""

    return Settings()
