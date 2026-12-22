"""Version-controlled Microsoft SQL Server schema migration runner."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import text
from src.db.sqlserver import SQLServerManager


_GO_BATCH_SPLITTER = re.compile(r"^\s*GO\s*$", flags=re.IGNORECASE | re.MULTILINE)


class SQLServerMigrationRunner:
    """Applies ordered .sql migration files to Microsoft SQL Server."""

    def __init__(self, db_manager: SQLServerManager, migrations_dir: str | Path = "migrations") -> None:
        self.db_manager = db_manager
        self.migrations_dir = Path(migrations_dir)

    def list_migration_files(self) -> list[Path]:
        if not self.migrations_dir.exists():
            return []
        return sorted(self.migrations_dir.glob("*.sql"))

    @staticmethod
    def split_batches(sql_content: str) -> list[str]:
        return [batch.strip() for batch in _GO_BATCH_SPLITTER.split(sql_content) if batch.strip()]

    def apply_all(self, ensure_db: bool = True) -> dict[str, Any]:
        """Run all pending migrations in order inside SQL Server transactions."""
        if ensure_db:
            self.db_manager.ensure_database_exists()

        files = self.list_migration_files()
        applied_now: list[str] = []
        skipped: list[str] = []

        # Ensure tracking table exists first
        with self.db_manager.transaction() as conn:
            conn.execute(
                text(
                    """
                    IF OBJECT_ID(N'dbo.schema_migrations', N'U') IS NULL
                    CREATE TABLE dbo.schema_migrations (
                        migration_id NVARCHAR(128) NOT NULL PRIMARY KEY,
                        applied_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME()
                    );
                    """
                )
            )
            existing = {
                row[0]
                for row in conn.execute(text("SELECT migration_id FROM dbo.schema_migrations")).fetchall()
            }

        for sql_file in files:
            mig_id = sql_file.name
            if mig_id in existing:
                skipped.append(mig_id)
                continue
            batches = self.split_batches(sql_file.read_text(encoding="utf-8"))
            with self.db_manager.transaction() as conn:
                for batch in batches:
                    conn.execute(text(batch))
                conn.execute(
                    text("INSERT INTO dbo.schema_migrations (migration_id) VALUES (:mig_id)"),
                    {"mig_id": mig_id},
                )
            applied_now.append(mig_id)

        return {
            "applied": applied_now,
            "skipped": skipped,
            "total_files": len(files),
        }
