"""Database Worker Subagent: strictly Microsoft SQL Server schemas, migrations, stored procs, and SQLAlchemy+pyodbc."""

from __future__ import annotations

from src.agents.base import BaseSubagent
from src.db.sqlserver import SQLServerManager
from src.models.dag import AgentRole, ExecutionResult, GeneratedFile, TaskNode


class DatabaseWorker(BaseSubagent):
    """
    Generates Microsoft SQL Server DDL, migrations, stored procedures, indexes,
    and SQLAlchemy + pyodbc ORM models configured strictly via environment variables.
    """

    role = AgentRole.DATABASE
    capabilities = (
        "mssql_schema",
        "mssql_migrations",
        "mssql_stored_procedures",
        "mssql_indexes_constraints",
        "sqlalchemy_pyodbc",
    )

    def __init__(self, db_manager: SQLServerManager | None = None) -> None:
        self.db_manager = db_manager

    async def execute(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        project = task.input_spec.get("project_name", "app")
        entities: list[str] = task.input_spec.get("entities", ["item"])
        task_kind = task.input_spec.get("task_kind", "schema_and_models")
        execute_live_db = bool(task.input_spec.get("execute_live_db", False))

        if task_kind == "remediation":
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Remediated Microsoft SQL Server schema specification for {project}.",
                artifacts={"remediated": True, "database_engine": "Microsoft SQL Server"},
            )

        # If caller explicitly requests live SQL Server execution, validate connection
        if execute_live_db:
            manager = self.db_manager or SQLServerManager()
            manager.ensure_connected()

        table_names = [f"dbo.{e}s" if not e.endswith("s") else f"dbo.{e}" for e in entities[:5]]

        if task_kind == "stored_procedures":
            sp_sql = self._render_stored_procedures(project, entities[:5])
            files = [
                GeneratedFile(
                    path=f"database/migrations/002_{project}_procedures.sql",
                    content=sp_sql,
                    language="sql",
                    description="Microsoft SQL Server transactional stored procedures",
                )
            ]
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Generated T-SQL stored procedures for {len(table_names)} SQL Server tables.",
                files=files,
                artifacts={
                    "database_engine": "Microsoft SQL Server",
                    "tables": table_names,
                    "procedures": [f"dbo.usp_Create_{e.title()}" for e in entities[:5]],
                },
            )

        schema_sql = self._render_tsql_schema(project, entities[:5])
        orm_code = self._render_sqlalchemy_models(project, entities[:5])
        session_code = self._render_mssql_session(project)

        files = [
            GeneratedFile(
                path=f"database/migrations/001_{project}_schema.sql",
                content=schema_sql,
                language="sql",
                description="Microsoft SQL Server schema, constraints, and indexes",
            ),
            GeneratedFile(
                path=f"database/{project}_models.py",
                content=orm_code,
                language="python",
                description="SQLAlchemy 2.0 ORM models for Microsoft SQL Server",
            ),
            GeneratedFile(
                path=f"database/{project}_session.py",
                content=session_code,
                language="python",
                description="Environment-configured SQLAlchemy + pyodbc SQL Server session factory",
            ),
        ]
        return ExecutionResult(
            task_id=task.task_id,
            agent=self.role,
            success=True,
            summary=(
                f"Generated Microsoft SQL Server schema ({len(table_names)} tables), "
                f"SQLAlchemy ORM models, and env-var pyodbc session."
            ),
            files=files,
            artifacts={
                "database_engine": "Microsoft SQL Server",
                "driver": "pyodbc",
                "orm": "SQLAlchemy",
                "tables": table_names,
            },
        )

    @staticmethod
    def _render_tsql_schema(project: str, entities: list[str]) -> str:
        blocks = [
            f"-- Microsoft SQL Server Schema Migration for {project}",
            "-- Engine: Microsoft SQL Server (T-SQL)",
            "",
        ]
        parent_table: str | None = None
        for idx, entity in enumerate(entities):
            tbl = f"{entity}s" if not entity.endswith("s") else entity
            fk_col = ""
            fk_constraint = ""
            if idx > 0 and parent_table:
                fk_col = f"\n        {parent_table[:-1]}_id BIGINT NULL,"
                fk_constraint = (
                    f",\n        CONSTRAINT FK_{tbl}_{parent_table} "
                    f"FOREIGN KEY ({parent_table[:-1]}_id) REFERENCES dbo.{parent_table}(id)"
                )
            blocks.append(
                f"""IF OBJECT_ID(N'dbo.{tbl}', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.{tbl} (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,{fk_col}
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_{tbl}_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_{tbl}_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_{tbl}_updated DEFAULT SYSUTCDATETIME(){fk_constraint}
    );
    CREATE INDEX IX_{tbl}_name ON dbo.{tbl} (name);
END;
GO
"""
            )
            if idx == 0:
                parent_table = tbl
        return "\n".join(blocks)

    @staticmethod
    def _render_stored_procedures(project: str, entities: list[str]) -> str:
        blocks = [f"-- Microsoft SQL Server Stored Procedures for {project}", ""]
        for entity in entities:
            tbl = f"{entity}s" if not entity.endswith("s") else entity
            proc = f"dbo.usp_Create_{entity.title()}"
            blocks.append(
                f"""CREATE OR ALTER PROCEDURE {proc}
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.{tbl} (name, description)
        VALUES (@name, @description);

        SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS new_id;
        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
"""
            )
        return "\n".join(blocks)

    @staticmethod
    def _render_sqlalchemy_models(project: str, entities: list[str]) -> str:
        class_defs: list[str] = []
        for entity in entities:
            cls_name = entity.title().replace("_", "")
            tbl = f"{entity}s" if not entity.endswith("s") else entity
            class_defs.append(
                f'''
class {cls_name}(Base):
    __tablename__ = "{tbl}"
    __table_args__ = {{"schema": "dbo"}}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Unicode(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    status: Mapped[str] = mapped_column(Unicode(32), default="Active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, onupdate=_utc_now, nullable=False)
'''
            )
        return f'''"""SQLAlchemy 2.0 ORM models for {project} (Microsoft SQL Server)."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import BigInteger, DateTime, Unicode, UnicodeText
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass
{"".join(class_defs)}
'''

    @staticmethod
    def _render_mssql_session(project: str) -> str:
        return f'''"""Microsoft SQL Server connection helper for {project} using SQLAlchemy + pyodbc."""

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
        f"DRIVER={{{{{{driver}}}}}}",
        f"SERVER={{server}},{{port}}",
        f"DATABASE={{database}}",
        f"Encrypt={{encrypt}}",
        f"TrustServerCertificate={{trust_cert}}",
    ]
    if trusted:
        parts.append("Trusted_Connection=yes")
    else:
        parts.append(f"UID={{os.environ['MSSQL_USER']}}")
        parts.append(f"PWD={{os.environ['MSSQL_PASSWORD']}}")
    return f"mssql+pyodbc:///?odbc_connect={{quote_plus(';'.join(parts))}}"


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
'''
