"""Microsoft SQL Server connection and transaction management via SQLAlchemy + pyodbc."""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from src.config import Settings, get_settings


class SQLServerError(RuntimeError):
    """Base error for Microsoft SQL Server operations."""


class SQLServerConfigError(SQLServerError):
    """Raised when required SQL Server environment variables are missing or invalid."""


class SQLServerConnectionError(SQLServerError):
    """Raised when connecting to Microsoft SQL Server fails."""


class SQLServerQueryError(SQLServerError):
    """Raised when executing a SQL Server query or transaction fails."""


_SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")


def sanitize_error_message(message: str, settings: Settings) -> str:
    """Strip any password or sensitive connection fragments from error strings."""
    cleaned = message
    if settings.mssql_password:
        cleaned = cleaned.replace(settings.mssql_password, "***REDACTED***")
    cleaned = re.sub(r"PWD=[^;]+", "PWD=***REDACTED***", cleaned, flags=re.IGNORECASE)
    return cleaned


class SQLServerManager:
    """Manages Microsoft SQL Server engines, sessions, transactions, and health checks."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None

    def _require_config(self) -> None:
        if not self.settings.has_sqlserver_config:
            raise SQLServerConfigError(
                "Microsoft SQL Server is not fully configured. Set MSSQL_SERVER, "
                "MSSQL_DATABASE, and either MSSQL_TRUSTED_CONNECTION=true or "
                "MSSQL_USER and MSSQL_PASSWORD via environment variables."
            )

    def get_engine(self, database_override: str | None = None) -> Engine:
        """Create or return a SQLAlchemy engine backed by pyodbc for SQL Server."""
        self._require_config()
        if database_override:
            url = self.settings.build_sqlalchemy_url(database_override=database_override)
            return create_engine(
                url,
                pool_pre_ping=True,
                future=True,
                fast_executemany=True,
            )

        if self._engine is None:
            url = self.settings.build_sqlalchemy_url()
            self._engine = create_engine(
                url,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10,
                future=True,
                fast_executemany=True,
            )
            self._session_factory = sessionmaker(
                bind=self._engine,
                autoflush=False,
                expire_on_commit=False,
            )
        return self._engine

    def test_connection(self) -> dict[str, Any]:
        """Verify live connectivity to Microsoft SQL Server and return structured diagnostics."""
        summary = self.settings.safe_sqlserver_summary()
        if not self.settings.has_sqlserver_config:
            return {
                **summary,
                "connected": False,
                "error_type": "SQLServerConfigError",
                "error": "SQL Server environment variables are not configured.",
            }
        try:
            engine = self.get_engine()
            with engine.connect() as conn:
                version = conn.execute(text("SELECT @@VERSION")).scalar_one()
                db_name = conn.execute(text("SELECT DB_NAME()")).scalar_one()
            return {
                **summary,
                "connected": True,
                "active_database": str(db_name),
                "server_version": str(version).splitlines()[0],
                "error": None,
            }
        except (OperationalError, SQLAlchemyError, Exception) as exc:
            safe_msg = sanitize_error_message(str(exc), self.settings)
            return {
                **summary,
                "connected": False,
                "error_type": "SQLServerConnectionError",
                "error": safe_msg,
            }

    def ensure_connected(self) -> dict[str, Any]:
        """Raise SQLServerConnectionError / SQLServerConfigError if SQL Server is unreachable."""
        self._require_config()
        status = self.test_connection()
        if not status["connected"]:
            raise SQLServerConnectionError(
                f"Failed to connect to Microsoft SQL Server at "
                f"{self.settings.mssql_server}:{self.settings.mssql_port}/{self.settings.mssql_database}: "
                f"{status['error']}"
            )
        return status

    def ensure_database_exists(self, database_name: str | None = None) -> None:
        """Create the target SQL Server database if it does not already exist."""
        self._require_config()
        target_db = database_name or self.settings.mssql_database
        if not _SAFE_IDENTIFIER_RE.match(target_db):
            raise SQLServerConfigError(f"Unsafe SQL Server database name: '{target_db}'.")

        master_engine = self.get_engine(database_override="master")
        try:
            with master_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                exists = conn.execute(
                    text("SELECT 1 FROM sys.databases WHERE name = :db_name"),
                    {"db_name": target_db},
                ).scalar_one_or_none()
                if not exists:
                    # Identifier validated against strict regex above
                    conn.execute(text(f"CREATE DATABASE [{target_db}]"))
        except SQLAlchemyError as exc:
            raise SQLServerConnectionError(
                f"Unable to verify or create SQL Server database '{target_db}': "
                f"{sanitize_error_message(str(exc), self.settings)}"
            ) from exc
        finally:
            master_engine.dispose()

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        """Yield a transactional SQLAlchemy connection with automatic commit/rollback."""
        engine = self.get_engine()
        try:
            with engine.begin() as conn:
                yield conn
        except OperationalError as exc:
            raise SQLServerConnectionError(
                f"SQL Server connection lost during transaction: "
                f"{sanitize_error_message(str(exc), self.settings)}"
            ) from exc
        except SQLAlchemyError as exc:
            raise SQLServerQueryError(
                f"SQL Server transaction rolled back: "
                f"{sanitize_error_message(str(exc), self.settings)}"
            ) from exc

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Yield a transactional ORM Session with automatic commit/rollback."""
        self.get_engine()
        assert self._session_factory is not None
        session = self._session_factory()
        try:
            with session.begin():
                yield session
        except OperationalError as exc:
            raise SQLServerConnectionError(
                f"SQL Server connection error in session: "
                f"{sanitize_error_message(str(exc), self.settings)}"
            ) from exc
        except SQLAlchemyError as exc:
            raise SQLServerQueryError(
                f"SQL Server session error: "
                f"{sanitize_error_message(str(exc), self.settings)}"
            ) from exc
        finally:
            session.close()

    def execute_parameterized(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a parameterized T-SQL statement safely inside a transaction."""
        with self.transaction() as conn:
            result = conn.execute(text(sql), params or {})
            if result.returns_rows:
                return [dict(row._mapping) for row in result.fetchall()]
            return []

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None
