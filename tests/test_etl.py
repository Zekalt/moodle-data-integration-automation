import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from etl import connect, run  # noqa: E402
from mock_moodle import MockMoodle  # noqa: E402


def count(con, sql, *args):
    return con.execute(sql, args).fetchone()[0]


class EtlTests(unittest.TestCase):

    def test_front_page_course_is_excluded(self):
        con = connect()
        run(con, MockMoodle())
        self.assertEqual(count(con, "SELECT COUNT(*) FROM MoodleCourses WHERE CourseId = 1"), 0)
        self.assertEqual(count(con, "SELECT COUNT(*) FROM MoodleCourses"), 12)

    def test_rerun_is_idempotent(self):
        con = connect()
        api = MockMoodle()
        run(con, api)
        before = [count(con, f"SELECT COUNT(*) FROM {t}") for t in ("MoodleEnrolments", "MoodleGradeItems")]
        run(con, api)
        after = [count(con, f"SELECT COUNT(*) FROM {t}") for t in ("MoodleEnrolments", "MoodleGradeItems")]
        self.assertEqual(before, after)

    def test_enrolments_reconcile_with_source(self):
        con = connect()
        api = MockMoodle()
        run(con, api)
        for cid, members in api.enrol.items():
            self.assertEqual(
                count(con, "SELECT COUNT(*) FROM MoodleEnrolments WHERE CourseId = ?", cid),
                len(members), f"course {cid}")

    def test_grades_reconcile_with_source(self):
        con = connect()
        api = MockMoodle()
        run(con, api)
        for cid, members in api.enrol.items():
            src = api.call("gradereport_user_get_grade_items", courseid=cid)
            expected = sum(len(ug["gradeitems"]) for ug in src["usergrades"])
            self.assertEqual(
                count(con, "SELECT COUNT(*) FROM MoodleGradeItems WHERE CourseId = ?", cid), expected)
            self.assertEqual(len(src["usergrades"]), len(members))

    def test_api_error_keeps_existing_rows_and_logs_skip(self):
        con = connect()
        run(con, MockMoodle())                       # healthy first run
        kept = count(con, "SELECT COUNT(*) FROM MoodleGradeItems WHERE CourseId = 104")
        self.assertGreater(kept, 0)
        summary = run(con, MockMoodle(broken_gradebook_courses={104}))
        self.assertEqual(summary["skipped"], 1)
        self.assertEqual(count(con, "SELECT COUNT(*) FROM MoodleGradeItems WHERE CourseId = 104"), kept)
        self.assertEqual(count(con, "SELECT COUNT(*) FROM ETL_Log WHERE Status='SKIPPED' AND CourseId=104"), 1)

    def test_failure_mid_run_leaves_course_untouched(self):
        con = connect()
        run(con, MockMoodle())
        before = count(con, "SELECT COUNT(*) FROM MoodleEnrolments WHERE CourseId = 107")
        summary = run(con, MockMoodle(fail_on_course=107))
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["ok"], 11)
        self.assertEqual(count(con, "SELECT COUNT(*) FROM MoodleEnrolments WHERE CourseId = 107"), before)

    def test_epoch_converted_to_datetime(self):
        con = connect()
        run(con, MockMoodle())
        self.assertEqual(count(con, "SELECT StartDate FROM MoodleCourses WHERE CourseId = 101"),
                         "2026-03-02 00:00:00")

    def test_ungraded_items_stay_null_not_zero(self):
        con = connect()
        api = MockMoodle()
        run(con, api)
        src_nulls = 0
        for cid in api.enrol:
            for ug in api.call("gradereport_user_get_grade_items", courseid=cid)["usergrades"]:
                src_nulls += sum(1 for gi in ug["gradeitems"] if gi["graderaw"] is None)
        self.assertGreater(src_nulls, 0)
        self.assertEqual(count(con, "SELECT COUNT(*) FROM MoodleGradeItems WHERE GradeRaw IS NULL"), src_nulls)

    def test_term_view_parses_short_name(self):
        con = connect()
        run(con, MockMoodle())
        row = con.execute("SELECT Trimester, TermYear, SubjectCode FROM vw_TermCourses WHERE CourseId = 107").fetchone()
        self.assertEqual(row, ("T2", 2026, "BUS101"))

    def test_guard_rejects_non_array_payload(self):
        from etl import replace_grade_items
        con = connect()
        self.assertIsNone(replace_grade_items(con, "t", 5, json.dumps({"exception": "x"})))
        self.assertEqual(replace_grade_items(con, "t", 5, "[]"), 0)


if __name__ == "__main__":
    unittest.main()
