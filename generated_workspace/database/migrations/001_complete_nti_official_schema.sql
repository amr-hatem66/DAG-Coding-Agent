-- Microsoft SQL Server Schema Migration for complete_nti_official
-- Engine: Microsoft SQL Server (T-SQL)

IF OBJECT_ID(N'dbo.tasks', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.tasks (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_tasks_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_tasks_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_tasks_updated DEFAULT SYSUTCDATETIME()
    );
    CREATE INDEX IX_tasks_name ON dbo.tasks (name);
END;
GO

IF OBJECT_ID(N'dbo.students', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.students (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        task_id BIGINT NULL,
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_students_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_students_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_students_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_students_tasks FOREIGN KEY (task_id) REFERENCES dbo.tasks(id)
    );
    CREATE INDEX IX_students_name ON dbo.students (name);
END;
GO

IF OBJECT_ID(N'dbo.courses', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.courses (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        task_id BIGINT NULL,
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_courses_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_courses_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_courses_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_courses_tasks FOREIGN KEY (task_id) REFERENCES dbo.tasks(id)
    );
    CREATE INDEX IX_courses_name ON dbo.courses (name);
END;
GO

IF OBJECT_ID(N'dbo.categorys', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.categorys (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        task_id BIGINT NULL,
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_categorys_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_categorys_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_categorys_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_categorys_tasks FOREIGN KEY (task_id) REFERENCES dbo.tasks(id)
    );
    CREATE INDEX IX_categorys_name ON dbo.categorys (name);
END;
GO

IF OBJECT_ID(N'dbo.accounts', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.accounts (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        task_id BIGINT NULL,
        name NVARCHAR(200) NOT NULL,
        description NVARCHAR(MAX) NULL,
        status NVARCHAR(32) NOT NULL CONSTRAINT DF_accounts_status DEFAULT N'Active',
        created_at DATETIME2(3) NOT NULL CONSTRAINT DF_accounts_created DEFAULT SYSUTCDATETIME(),
        updated_at DATETIME2(3) NOT NULL CONSTRAINT DF_accounts_updated DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_accounts_tasks FOREIGN KEY (task_id) REFERENCES dbo.tasks(id)
    );
    CREATE INDEX IX_accounts_name ON dbo.accounts (name);
END;
GO
