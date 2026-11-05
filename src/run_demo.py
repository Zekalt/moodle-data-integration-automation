"""Run the demo pipeline twice against the simulated Moodle and print checks.

Usage:  python src/run_demo.py [output.db]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from etl import connect, run  # noqa: E402
from mock_moodle import MockMoodle  # noqa: E402

TABLES = ["MoodleCourses", "MoodleEnrolments", "MoodleGradeItems"]


def counts(con):
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def main():
    db = sys.argv[1] if len(sys.argv) > 1 else "demo_moodle_etl.db"
    Path(db).unlink(missing_ok=True)
    con = connect(db)
    api = MockMoodle(broken_gradebook_courses={104})

    first = run(con, api)
    c1 = counts(con)
    second = run(con, api)
    c2 = counts(con)

    print("Run 1:", first)
    print("Run 2:", second)
    print("Row counts after run 1:", c1)
    print("Row counts after run 2:", c2, "(must equal run 1: no duplicates)")
    print("\nTerm view sample:")
    for row in con.execute("SELECT * FROM vw_TermCourses ORDER BY CourseId LIMIT 4"):
        print("  ", row)
    print("\nSkipped steps logged:")
    for row in con.execute("SELECT RunId, TableName, CourseId, Status, Message FROM ETL_Log WHERE Status <> 'OK'"):
        print("  ", row)
    print(f"\nDatabase written to {db}")


if __name__ == "__main__":
    main()
