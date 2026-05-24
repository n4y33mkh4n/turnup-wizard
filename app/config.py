"""Application configuration loaded from environment / .env file."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Operator auth
    operator_username: str = "admin"
    operator_password: str = "change-me"
    session_secret: str = "change-me"

    # Netbox
    netbox_url: str = "http://localhost:8000"
    netbox_token: str = ""

    # Devices
    device_username: str = "admin"
    device_password: str = "change-me"

    # Behavior
    execute_enabled: bool = False
    audit_log_path: str = "audit.jsonl"


settings = Settings()
