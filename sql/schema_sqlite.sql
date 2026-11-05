-- Demo schema (SQLite). Mirrors the single-layer design of the original
-- SQL Server database: one table per Moodle function, no foreign keys,
-- plus an ETL log. LoadedAt records when each row was last written.

CREATE TABLE IF NOT EXISTS MoodleCourses (
    CourseId    INTEGER PRIMARY KEY,
    ShortName   TEXT NOT NULL,
    FullName    TEXT,
    StartDate   TEXT,              -- converted from Unix epoch
    LoadedAt    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS MoodleEnrolments (
    CourseId    INTEGER NOT NULL,
    UserId      INTEGER NOT NULL,
    FirstName   TEXT,
    LastName    TEXT,
    Email       TEXT,
    RoleName    TEXT,
    LastAccess  TEXT,              -- converted from Unix epoch
    LoadedAt    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_enrol_course ON MoodleEnrolments(CourseId);

CREATE TABLE IF NOT EXISTS MoodleGradeItems (
    CourseId    INTEGER NOT NULL,
    UserId      INTEGER NOT NULL,
    ItemId      INTEGER NOT NULL,
    ItemName    TEXT,
    GradeRaw    REAL,              -- NULL = not graded
    GradeMax    REAL,
    LoadedAt    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_grade_course ON MoodleGradeItems(CourseId);

CREATE TABLE IF NOT EXISTS ETL_Log (
    LogId       INTEGER PRIMARY KEY AUTOINCREMENT,
    RunId       TEXT NOT NULL,
    TableName   TEXT NOT NULL,
    CourseId    INTEGER,
    Status      TEXT NOT NULL,     -- OK / SKIPPED / FAILED
    RowsWritten INTEGER,
    Message     TEXT,
    LoggedAt    TEXT NOT NULL
);

-- Business logic lives in views, not in the report layer.
-- Term is parsed from the course short name, e.g. 'T2-2026-BUS101'.
CREATE VIEW IF NOT EXISTS vw_TermCourses AS
SELECT
    CourseId,
    ShortName,
    substr(ShortName, 1, 2)                         AS Trimester,
    CAST(substr(ShortName, 4, 4) AS INTEGER)        AS TermYear,
    substr(ShortName, 9)                            AS SubjectCode,
    substr(ShortName, 4, 4) || ' ' || substr(ShortName, 1, 2) AS TermSort
FROM MoodleCourses
WHERE ShortName GLOB 'T[1-3]-[0-9][0-9][0-9][0-9]-*';
