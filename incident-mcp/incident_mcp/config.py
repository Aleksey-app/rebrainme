"""Aplicacion settings, cargados de .env mediante pydantic-settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    STAND_DATABASE_URL: str
    STAND_RUNBOOKS_DIR: str
    LOG_LEVEL: str = "INFO"


settings = Settings()
