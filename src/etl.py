"""Moodle -> SQL extract-and-load demo.

Reproduces, in Python + SQLite, the pattern used in the original
Power Automate + SQL Server pipeline:

  1. Get the course list and upsert it (MERGE-style).
  2. Loop over courses. For each course and each Moodle function:
       - call the API once,
       - pass the WHOLE JSON array to one SQL statement block that deletes the
         course's existing slice and inserts the new rows (OPENJSON in T-SQL,
         json_each here).
  3. Guard: if the API returned an error object instead of an array, log
     SKIPPED and keep the existing rows (never delete-then-insert-nothing).
  4. Each course is its own transaction, so a failure mid-run leaves earlier
     courses committed and the failed course untouched.

The API is simulated (see mock_moodle.py). Nothing here talks to a real Moodle.
"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema_sqlite.sql"
FRONT_PAGE_COURSE_ID = 1


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(path=":memory:"):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    return con


def log(con, run_id, table, course_id, status, rows=None, message=None):
    con.execute(
        "INSERT INTO ETL_Log (RunId, TableName, CourseId, Status, RowsWritten, Message, LoggedAt)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, table, course_id, status, rows, message, now_iso()),
    )


def is_json_array(con, payload):
    return con.execute("SELECT json_type(?) = 'array'", (payload,)).fetchone()[0] == 1


# ---------------------------------------------------------------- bulk procs
# Each function below plays the role of one stored procedure.

def upsert_courses(con, courses_json):
    """Equivalent of usp_BulkUpsert_MoodleCourses (MERGE). Filters the front page."""
    con.execute(
        """
        INSERT INTO MoodleCourses (CourseId, ShortName, FullName, StartDate, LoadedAt)
        SELECT json_extract(value, '$.id'),
               json_extract(value, '$.shortname'),
               json_extract(value, '$.fullname'),
               datetime(json_extract(value, '$.startdate'), 'unixepoch'),
               ?
        FROM json_each(?)
        WHERE json_extract(value, '$.id') <> ?
        ON CONFLICT(CourseId) DO UPDATE SET
            ShortName = excluded.ShortName,
            FullName  = excluded.FullName,
            StartDate = excluded.StartDate,
            LoadedAt  = excluded.LoadedAt
        """,
        (now_iso(), courses_json, FRONT_PAGE_COURSE_ID),
    )


def replace_enrolments(con, course_id, users_json):
    """Equivalent of usp_BulkReplace_MoodleEnrolments: delete course slice + bulk insert."""
    con.execute("DELETE FROM MoodleEnrolments WHERE CourseId = ?", (course_id,))
    cur = con.execute(
        """
        INSERT INTO MoodleEnrolments (CourseId, UserId, FirstName, LastName, Email, RoleName, LastAccess, LoadedAt)
        SELECT ?, json_extract(u.value, '$.id'), json_extract(u.value, '$.firstname'),
               json_extract(u.value, '$.lastname'), json_extract(u.value, '$.email'),
               json_extract(r.value, '$.shortname'),
               CASE WHEN json_extract(u.value, '$.lastaccess') > 0
                    THEN datetime(json_extract(u.value, '$.lastaccess'), 'unixepoch') END,
               ?
        FROM json_each(?) AS u
        LEFT JOIN json_each(json_extract(u.value, '$.roles')) AS r
        """,
        (course_id, now_iso(), users_json),
    )
    return cur.rowcount


def replace_grade_items(con, run_id, course_id, payload):
    """Equivalent of usp_BulkReplace_MoodleGradeItems, including the guard.

    payload is the 'usergrades' array as text, or the raw error object as text
    when Moodle returned an exception. Returns rows written, or None if skipped.
    """
    if not is_json_array(con, payload):
        log(con, run_id, "MoodleGradeItems", course_id, "SKIPPED", 0, payload[:400])
        return None
    con.execute("DELETE FROM MoodleGradeItems WHERE CourseId = ?", (course_id,))
    cur = con.execute(
        """
        INSERT INTO MoodleGradeItems (CourseId, UserId, ItemId, ItemName, GradeRaw, GradeMax, LoadedAt)
        SELECT ?, json_extract(ug.value, '$.userid'),
               json_extract(gi.value, '$.id'), json_extract(gi.value, '$.itemname'),
               json_extract(gi.value, '$.graderaw'), json_extract(gi.value, '$.grademax'), ?
        FROM json_each(?) AS ug
        CROSS JOIN json_each(json_extract(ug.value, '$.gradeitems')) AS gi
        """,
        (course_id, now_iso(), payload),
    )
    return cur.rowcount


# ---------------------------------------------------------------- the "flow"

def run(con, api):
    """One scheduled run. Returns a summary dict."""
    run_id = uuid.uuid4().hex[:8]
    summary = {"run_id": run_id, "courses": 0, "ok": 0, "skipped": 0, "failed": 0}

    courses = api.call("core_course_get_courses_by_field")["courses"]
    with con:
        upsert_courses(con, json.dumps(courses))
        log(con, run_id, "MoodleCourses", None, "OK", len(courses) - 1)

    for course in courses:
        cid = course["id"]
        if cid == FRONT_PAGE_COURSE_ID:
            continue
        summary["courses"] += 1
        try:
            users = api.call("core_enrol_get_enrolled_users", courseid=cid)
            grades = api.call("gradereport_user_get_grade_items", courseid=cid)
            # Same shape as the flow expression: pass the array if present,
            # otherwise pass the error body so the proc can log and skip.
            if isinstance(grades, dict) and "exception" not in grades:
                grade_payload = json.dumps(grades.get("usergrades", []))
            else:
                grade_payload = json.dumps(grades)
            with con:  # one transaction per course
                n_enrol = replace_enrolments(con, cid, json.dumps(users))
                log(con, run_id, "MoodleEnrolments", cid, "OK", n_enrol)
                n_grades = replace_grade_items(con, run_id, cid, grade_payload)
                if n_grades is None:
                    summary["skipped"] += 1
                else:
                    log(con, run_id, "MoodleGradeItems", cid, "OK", n_grades)
            summary["ok"] += 1
        except Exception as exc:  # noqa: BLE001 - mirrors a Catch scope
            with con:
                log(con, run_id, "COURSE", cid, "FAILED", 0, str(exc)[:400])
            summary["failed"] += 1
    return summary
