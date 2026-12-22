-- =============================================================================
-- Migration 002: SQL Server Stored Procedures for DAG Execution Tracking
-- =============================================================================

CREATE OR ALTER PROCEDURE dbo.usp_UpdateTaskStatus
    @dag_id NVARCHAR(64),
    @task_id NVARCHAR(64),
    @status NVARCHAR(32),
    @execution_result_json NVARCHAR(MAX) = NULL,
    @error_message NVARCHAR(MAX) = NULL,
    @duration_ms INT = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        UPDATE dbo.dag_tasks
        SET
            status = @status,
            execution_result_json = COALESCE(@execution_result_json, execution_result_json),
            error_message = COALESCE(@error_message, error_message),
            duration_ms = COALESCE(@duration_ms, duration_ms),
            started_at = CASE WHEN @status = N'Running' AND started_at IS NULL THEN SYSUTCDATETIME() ELSE started_at END,
            completed_at = CASE WHEN @status IN (N'Completed', N'Failed') THEN SYSUTCDATETIME() ELSE completed_at END
        WHERE dag_id = @dag_id AND task_id = @task_id;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO

CREATE OR ALTER PROCEDURE dbo.usp_GetRunSummary
    @run_id NVARCHAR(64)
AS
BEGIN
    SET NOCOUNT ON;
    SELECT
        r.run_id,
        r.status,
        r.current_dag_version,
        r.requires_database,
        r.created_at,
        r.updated_at,
        COUNT(t.id) AS total_tasks,
        SUM(CASE WHEN t.status = N'Completed' THEN 1 ELSE 0 END) AS completed_tasks,
        SUM(CASE WHEN t.status = N'Failed' THEN 1 ELSE 0 END) AS failed_tasks,
        SUM(CASE WHEN t.status = N'Blocked' THEN 1 ELSE 0 END) AS blocked_tasks
    FROM dbo.execution_runs r
    LEFT JOIN dbo.dag_versions v
        ON v.run_id = r.run_id AND v.version = r.current_dag_version
    LEFT JOIN dbo.dag_tasks t
        ON t.dag_id = v.dag_id
    WHERE r.run_id = @run_id
    GROUP BY r.run_id, r.status, r.current_dag_version, r.requires_database, r.created_at, r.updated_at;
END;
GO
