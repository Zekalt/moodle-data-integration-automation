"""Simulated Moodle web-service API.

This is NOT a Moodle connector. It returns JSON shaped like the Moodle REST
functions used in the original project, generated from a fixed random seed,
so the ETL can be demonstrated and tested without any real system.

Simulated functions:
    core_course_get_courses_by_field
    core_enrol_get_enrolled_users
    gradereport_user_get_grade_items
"""

import random
from datetime import datetime, timezone

TERMS = ["T1-2026", "T2-2026"]
SUBJECTS = ["BUS101", "BUS102", "DAT201", "DAT202", "MGT301", "ACC110"]
FIRST = ["Alex", "Sam", "Jordan", "Taylor", "Morgan", "Riley", "Casey", "Jamie",
         "Avery", "Quinn", "Harper", "Rowan", "Emerson", "Sky", "Reese", "Drew"]
LAST = ["Nguyen", "Smith", "Patel", "Kim", "Brown", "Garcia", "Wilson", "Lee",
        "Martin", "Chen", "Singh", "Lopez", "Walker", "Young", "Hall", "Allen"]


def _epoch(y, m, d):
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp())


class MockMoodle:
    """Deterministic fake Moodle site.

    broken_gradebook_courses: course ids whose grade report returns a Moodle
    exception object instead of data (reproduces a real failure mode where one
    function failed for a handful of courses).
    """

    def __init__(self, seed=42, students=60, broken_gradebook_courses=(), fail_on_course=None):
        self.rng = random.Random(seed)
        self.broken = set(broken_gradebook_courses)
        self.fail_on_course = fail_on_course
        self.calls = 0
        self._build(students)

    def _build(self, n_students):
        rng = self.rng
        # id 1 is Moodle's front-page "site" course and must be filtered out by the ETL.
        self.courses = [{"id": 1, "shortname": "SITE", "fullname": "Front page", "startdate": 0}]
        cid = 100
        for term in TERMS:
            month = 3 if term.startswith("T1") else 6
            for subj in SUBJECTS:
                cid += 1
                self.courses.append({
                    "id": cid,
                    "shortname": f"{term}-{subj}",
                    "fullname": f"{subj} Demo Subject ({term})",
                    "startdate": _epoch(2026, month, 2),
                })
        self.users = []
        for i in range(n_students):
            uid = 1000 + i
            self.users.append({
                "id": uid,
                "firstname": rng.choice(FIRST),
                "lastname": rng.choice(LAST),
                "email": f"demo{uid}@example.edu",
                "lastaccess": _epoch(2026, 9, 1) + rng.randint(0, 40) * 86400,
            })
        self.enrol = {}
        for c in self.courses[1:]:
            members = rng.sample(self.users, rng.randint(8, 20))
            self.enrol[c["id"]] = members

    def call(self, wsfunction, **params):
        """Single entry point, mirroring server.php?wsfunction=..."""
        self.calls += 1
        course_id = params.get("courseid")
        if self.fail_on_course is not None and course_id == self.fail_on_course:
            raise ConnectionError(f"simulated network drop on course {course_id}")
        if wsfunction == "core_course_get_courses_by_field":
            return {"courses": [dict(c) for c in self.courses], "warnings": []}
        if wsfunction == "core_enrol_get_enrolled_users":
            out = []
            for u in self.enrol.get(course_id, []):
                row = dict(u)
                row["roles"] = [{"roleid": 5, "shortname": "student"}]
                out.append(row)
            return out
        if wsfunction == "gradereport_user_get_grade_items":
            if course_id in self.broken:
                return {"exception": "invalid_response_exception",
                        "errorcode": "invalidresponse",
                        "message": "Invalid response value detected"}
            rng = random.Random(course_id)  # stable per course
            usergrades = []
            for u in self.enrol.get(course_id, []):
                items = []
                for n, mx in ((1, 30), (2, 30), (3, 40)):
                    graded = rng.random() > 0.1
                    items.append({
                        "id": course_id * 10 + n,
                        "itemname": f"Assessment {n}",
                        "graderaw": round(rng.uniform(0.3, 1.0) * mx, 1) if graded else None,
                        "grademax": mx,
                    })
                usergrades.append({"userid": u["id"], "gradeitems": items})
            return {"usergrades": usergrades, "warnings": []}
        return {"exception": "invalid_parameter_exception", "message": f"unknown function {wsfunction}"}
