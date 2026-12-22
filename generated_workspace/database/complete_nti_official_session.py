"""Microsoft SQL Server connection helper for complete_nti_official using SQLAlchemy + pyodbc."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator
from urllib.parse import quote_plus
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker


def build_mssql_url() -> str:
    """Build mssql+pyodbc URL strictly from environment variables."""
    driver = os.getenv("MSSQL_DRIVER", "ODBC Driver 18 for SQL Server")
    server = os.environ["MSSQL_SERVER"]
    port = os.getenv("MSSQL_PORT", "1433")
    database = os.environ["MSSQL_DATABASE"]
    encrypt = os.getenv("MSSQL_ENCRYPT", "yes")
    trust_cert = os.getenv("MSSQL_TRUST_SERVER_CERTIFICATE", "yes")
    trusted = os.getenv("MSSQL_TRUSTED_CONNECTION", "false").lower() == "true"

    parts = [
        f"DRIVER={{{driver}}}",
        f"SERVER={server},{port}",
        f"DATABASE={database}",
        f"Encrypt={encrypt}",
        f"TrustServerCertificate={trust_cert}",
    ]
    if trusted:
        parts.append("Trusted_Connection=yes")
    else:
        parts.append(f"UID={os.environ['MSSQL_USER']}")
        parts.append(f"PWD={os.environ['MSSQL_PASSWORD']}")
    return f"mssql+pyodbc:///?odbc_connect={quote_plus(';'.join(parts))}"


def create_mssql_engine():
    return create_engine(build_mssql_url(), pool_pre_ping=True, future=True)


@contextmanager
def mssql_session() -> Iterator[Session]:
    engine = create_mssql_engine()
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        with session.begin():
            yield session
    finally:
        session.close()
        engine.dispose()


def ping_sql_server() -> bool:
    engine = create_mssql_engine()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    finally:
        engine.dispose()
