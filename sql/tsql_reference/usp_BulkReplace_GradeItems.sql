/*
  REFERENCE PATTERN (T-SQL) - written for this portfolio.
  Shows the shape of the stored procedures used in the original SQL Server
  pipeline. It is not the original code, uses illustrative table/column names,
  and has NOT been executed as part of this repository (the runnable demo uses
  SQLite; see src/etl.py, which implements the same logic and is tested).

  Pattern:
    - Power Automate passes one course's whole JSON array as NVARCHAR(MAX)
    - Guard: if the payload is not a JSON array (Moodle returned an error
      object), log SKIPPED and return WITHOUT deleting existing rows
    - Otherwise DELETE the course's slice and INSERT ... FROM OPENJSON
      in one transaction (one round trip per course instead of one per row)
*/
CREATE OR ALTER PROCEDURE dbo.usp_BulkReplace_GradeItems
    @CourseId        INT,
    @UserGradesJson  NVARCHAR(MAX)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF ISJSON(@UserGradesJson) = 0 OR LEFT(LTRIM(@UserGradesJson), 1) <> '['
    BEGIN
        INSERT INTO dbo.ETL_Log (TableName, CourseId, Status, RowsWritten, Message, LoggedAt)
        VALUES ('GradeItems', @CourseId, 'SKIPPED', 0, LEFT(@UserGradesJson, 400), SYSUTCDATETIME());
        RETURN;
    END;

    BEGIN TRANSACTION;

    DELETE FROM dbo.GradeItems WHERE CourseId = @CourseId;

    INSERT INTO dbo.GradeItems (CourseId, UserId, ItemId, ItemName, GradeRaw, GradeMax, LoadedAt)
    SELECT  @CourseId,
            ug.userid,
            gi.id,
            gi.itemname,
            gi.graderaw,
            gi.grademax,
            SYSUTCDATETIME()
    FROM OPENJSON(@UserGradesJson)
         WITH (userid INT '$.userid', gradeitems NVARCHAR(MAX) '$.gradeitems' AS JSON) AS ug
    CROSS APPLY OPENJSON(ug.gradeitems)
         WITH (id INT, itemname NVARCHAR(255), graderaw DECIMAL(10,2), grademax DECIMAL(10,2)) AS gi;

    INSERT INTO dbo.ETL_Log (TableName, CourseId, Status, RowsWritten, LoggedAt)
    VALUES ('GradeItems', @CourseId, 'OK', @@ROWCOUNT, SYSUTCDATETIME());

    COMMIT TRANSACTION;
END;
GO

/* Unix epoch -> datetime, as used for due dates / last access:
   DATEADD(SECOND, NULLIF(duedate, 0), '1970-01-01')   -- 0 means "not set" in Moodle */
