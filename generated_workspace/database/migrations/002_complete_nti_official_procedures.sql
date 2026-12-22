-- Microsoft SQL Server Stored Procedures for complete_nti_official

CREATE OR ALTER PROCEDURE dbo.usp_Create_Task
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.tasks (name, description)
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

CREATE OR ALTER PROCEDURE dbo.usp_Create_Student
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.students (name, description)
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

CREATE OR ALTER PROCEDURE dbo.usp_Create_Course
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.courses (name, description)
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

CREATE OR ALTER PROCEDURE dbo.usp_Create_Category
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.categorys (name, description)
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

CREATE OR ALTER PROCEDURE dbo.usp_Create_Account
    @name NVARCHAR(200),
    @description NVARCHAR(MAX) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    BEGIN TRANSACTION;
    BEGIN TRY
        INSERT INTO dbo.accounts (name, description)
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
