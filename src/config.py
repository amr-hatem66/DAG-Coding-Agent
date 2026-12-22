"""Application configuration loaded strictly from environment variables."""

from __future__ import annotations

import os
from urllib.parse import quote_plus
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Microsoft SQL Server settings (no hardcoded credentials)
    mssql_server: str = Field(default="", alias="MSSQL_SERVER")
    mssql_port: int = Field(default=0, alias="MSSQL_PORT")
    mssql_database: str = Field(default="", alias="MSSQL_DATABASE")
    mssql_user: str = Field(default="", alias="MSSQL_USER")
    mssql_password: str = Field(default="", alias="MSSQL_PASSWORD")
    mssql_driver: str = Field(default="ODBC Driver 18 for SQL Server", alias="MSSQL_DRIVER")
    mssql_trusted_connection: bool = Field(default=False, alias="MSSQL_TRUSTED_CONNECTION")
    mssql_encrypt: str = Field(default="yes", alias="MSSQL_ENCRYPT")
    mssql_trust_server_certificate: str = Field(default="yes", alias="MSSQL_TRUST_SERVER_CERTIFICATE")
    mssql_connection_timeout: int = Field(default=5, alias="MSSQL_CONNECTION_TIMEOUT")

    # Optional LLM configuration
    llm_provider: str = Field(default="heuristic", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="", alias="LLM_MODEL")

    # Execution settings
    target_workspace: str = Field(default="./generated_workspace", alias="TARGET_WORKSPACE")
    max_parallel_tasks: int = Field(default=4, alias="MAX_PARALLEL_TASKS")
    max_replan_versions: int = Field(default=3, alias="MAX_REPLAN_VERSIONS")
    max_task_retries: int = Field(default=1, alias="MAX_TASK_RETRIES")

    # API settings
    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")

    @property
    def has_sqlserver_config(self) -> bool:
        """Return True if minimum SQL Server connection variables are configured."""
        if not self.mssql_server or not self.mssql_database:
            return False
        if self.mssql_trusted_connection:
            return True
        return bool(self.mssql_user and self.mssql_password)

    def build_odbc_connection_string(self, database_override: str | None = None) -> str:
        """Build a pyodbc connection string for Microsoft SQL Server."""
        db_name = database_override or self.mssql_database
        server_expr = f"{self.mssql_server},{self.mssql_port}" if self.mssql_port > 0 else self.mssql_server
        parts = [
            f"DRIVER={{{self.mssql_driver}}}",
            f"SERVER={server_expr}",
            f"DATABASE={db_name}",
            f"Encrypt={self.mssql_encrypt}",
            f"TrustServerCertificate={self.mssql_trust_server_certificate}",
            f"Connection Timeout={self.mssql_connection_timeout}",
        ]
        if self.mssql_trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={self.mssql_user}")
            parts.append(f"PWD={self.mssql_password}")
        return ";".join(parts)

    def build_sqlalchemy_url(self, database_override: str | None = None) -> str:
        """Build a SQLAlchemy mssql+pyodbc URL without exposing raw credentials in logs."""
        odbc_str = self.build_odbc_connection_string(database_override=database_override)
        return f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc_str)}"

    def safe_sqlserver_summary(self) -> dict[str, str | int | bool]:
        """Return non-sensitive SQL Server connection details for diagnostics and UI."""
        return {
            "configured": self.has_sqlserver_config,
            "server": self.mssql_server or "(unset)",
            "port": self.mssql_port,
            "database": self.mssql_database or "(unset)",
            "driver": self.mssql_driver,
            "trusted_connection": self.mssql_trusted_connection,
            "user_configured": bool(self.mssql_user),
            "password_configured": bool(self.mssql_password),
        }


def get_settings() -> Settings:
    """Create a fresh Settings instance from the current environment."""
    return Settings()
