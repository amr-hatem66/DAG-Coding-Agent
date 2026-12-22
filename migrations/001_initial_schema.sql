-- =============================================================================
-- Migration 001: Initial Microsoft SQL Server Schema for Dynamic DAG Agent
-- =============================================================================

IF OBJECT_ID(N'dbo.schema_migrations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.schema_migrations (
        migration_id NVARCHAR(128) NOT NULL PRIMARY KEY,
        applied_at DATETIME2(3) NOT NULL CONSTRAINT DF_schema_migrations_applied_at DEFAULT SYSUTCDATETIME()
    );
END;
GO

IF OBJECT_ID(N'dbo.execution_runs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.execution_runs (
        run_id NVARCHAR(64) NOT NULL PRIMARY KEY,
        user_request NVARCHAR(MAX) NOT NULL,
        workspace_path NVARCHAR(512) NOT NULL,
        status NVARCHAR(32) NOT NULL,
        current_dag_version INT NOT NULL CONSTRAINT DF_execution_runs_version DEFAULT 1,
        requires_database BIT NOT NULL CONSTRAINT DF_execution_runs_req_db DEFAULT 0,
        summary_json NVARCHAR(MAX) NULL,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_runs_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_execution_runs_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT CK_execution_runs_status CHECK (status IN (N'Pending', N'Planning', N'Running', N'Integrating', N'Recovering', N'Completed', N'Failed'))
    );
    CREATE INDEX IX_execution_runs_status_created ON dbo.execution_runs (status, created_at DESC);
END;
GO

IF OBJECT_ID(N'dbo.dag_versions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.dag_versions (
        dag_id NVARCHAR(64) NOT NULL PRIMARY KEY,
        run_id NVARCHAR(64) NOT NULL,
        version INT NOT NULL,
        reason NVARCHAR(512) NULL,
        dag_json NVARCHAR(MAX) NOT NULL,
        mermaid_diagram NVARCHAR(MAX) NULL,
        is_valid BIT NOT NULL CONSTRAINT DF_dag_versions_valid DEFAULT 1,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_dag_versions_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_dag_versions_run FOREIGN KEY (run_id) REFERENCES dbo.execution_runs(run_id) ON DELETE CASCADE,
        CONSTRAINT UQ_dag_versions_run_ver UNIQUE (run_id, version)
    );
END;
GO

IF OBJECT_ID(N'dbo.dag_tasks', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.dag_tasks (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        dag_id NVARCHAR(64) NOT NULL,
        run_id NVARCHAR(64) NOT NULL,
        task_id NVARCHAR(64) NOT NULL,
        title NVARCHAR(256) NOT NULL,
        description NVARCHAR(MAX) NOT NULL,
        assigned_agent NVARCHAR(64) NOT NULL,
        status NVARCHAR(32) NOT NULL,
        input_spec_json NVARCHAR(MAX) NULL,
        expected_output NVARCHAR(MAX) NULL,
        execution_result_json NVARCHAR(MAX) NULL,
        error_message NVARCHAR(MAX) NULL,
        retry_count INT NOT NULL CONSTRAINT DF_dag_tasks_retry DEFAULT 0,
        started_at DATETIME2(3) NULL,
        completed_at DATETIME2(3) NULL,
        duration_ms INT NULL,
        CONSTRAINT FK_dag_tasks_dag FOREIGN KEY (dag_id) REFERENCES dbo.dag_versions(dag_id) ON DELETE CASCADE,
        CONSTRAINT UQ_dag_tasks_dag_task UNIQUE (dag_id, task_id),
        CONSTRAINT CK_dag_tasks_agent CHECK (assigned_agent IN (N'FrontendWorker', N'BackendWorker', N'DatabaseWorker', N'QAWorker')),
        CONSTRAINT CK_dag_tasks_status CHECK (status IN (N'Pending', N'Ready', N'Running', N'Completed', N'Failed', N'Blocked'))
    );
    CREATE INDEX IX_dag_tasks_run_status ON dbo.dag_tasks (run_id, status);
END;
GO

IF OBJECT_ID(N'dbo.dag_edges', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.dag_edges (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        dag_id NVARCHAR(64) NOT NULL,
        source_task_id NVARCHAR(64) NOT NULL,
        target_task_id NVARCHAR(64) NOT NULL,
        CONSTRAINT FK_dag_edges_dag FOREIGN KEY (dag_id) REFERENCES dbo.dag_versions(dag_id) ON DELETE CASCADE,
        CONSTRAINT UQ_dag_edges_pair UNIQUE (dag_id, source_task_id, target_task_id),
        CONSTRAINT CK_dag_edges_no_self_loop CHECK (source_task_id <> target_task_id)
    );
END;
GO

IF OBJECT_ID(N'dbo.recovery_logs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.recovery_logs (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        run_id NVARCHAR(64) NOT NULL,
        failed_dag_version INT NOT NULL,
        new_dag_version INT NULL,
        failed_task_id NVARCHAR(64) NOT NULL,
        error_type NVARCHAR(128) NOT NULL,
        error_message NVARCHAR(MAX) NOT NULL,
        action_taken NVARCHAR(64) NOT NULL,
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_recovery_logs_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_recovery_logs_run FOREIGN KEY (run_id) REFERENCES dbo.execution_runs(run_id) ON DELETE CASCADE
    );
    CREATE INDEX IX_recovery_logs_run ON dbo.recovery_logs (run_id, created_at);
END;
GO
