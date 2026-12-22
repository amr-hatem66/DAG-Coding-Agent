"""SQLAlchemy 2.0 ORM models mapped to Microsoft SQL Server tables."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Unicode, UnicodeText
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for Microsoft SQL Server ORM entities."""


class ExecutionRunORM(Base):
    __tablename__ = "execution_runs"
    __table_args__ = {"schema": "dbo"}

    run_id: Mapped[str] = mapped_column(Unicode(64), primary_key=True)
    user_request: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    workspace_path: Mapped[str] = mapped_column(Unicode(512), nullable=False)
    status: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    current_dag_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    requires_database: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary_json: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, onupdate=_utc_now, nullable=False)


class DAGVersionORM(Base):
    __tablename__ = "dag_versions"
    __table_args__ = {"schema": "dbo"}

    dag_id: Mapped[str] = mapped_column(Unicode(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        Unicode(64),
        ForeignKey("dbo.execution_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(Unicode(512), nullable=True)
    dag_json: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    mermaid_diagram: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, nullable=False)


class DAGTaskORM(Base):
    __tablename__ = "dag_tasks"
    __table_args__ = {"schema": "dbo"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dag_id: Mapped[str] = mapped_column(
        Unicode(64),
        ForeignKey("dbo.dag_versions.dag_id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    task_id: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    title: Mapped[str] = mapped_column(Unicode(256), nullable=False)
    description: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    assigned_agent: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    status: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    input_spec_json: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    expected_output: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    execution_result_json: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    error_message: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class DAGEdgeORM(Base):
    __tablename__ = "dag_edges"
    __table_args__ = {"schema": "dbo"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dag_id: Mapped[str] = mapped_column(
        Unicode(64),
        ForeignKey("dbo.dag_versions.dag_id", ondelete="CASCADE"),
        nullable=False,
    )
    source_task_id: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    target_task_id: Mapped[str] = mapped_column(Unicode(64), nullable=False)


class RecoveryLogORM(Base):
    __tablename__ = "recovery_logs"
    __table_args__ = {"schema": "dbo"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        Unicode(64),
        ForeignKey("dbo.execution_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    failed_dag_version: Mapped[int] = mapped_column(Integer, nullable=False)
    new_dag_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failed_task_id: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    error_type: Mapped[str] = mapped_column(Unicode(128), nullable=False)
    error_message: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    action_taken: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now, nullable=False)
