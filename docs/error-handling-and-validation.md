# Error handling, validation and reconciliation

## What can go wrong, and what happens

**Moodle returns an error instead of data.** This really happened. A few courses' gradebooks started returning `invalid_response_exception`. My flow had a fallback to an empty array, which would have meant "delete this course's grades and insert nothing". The stored procedure now checks that it has received a JSON array. If it hasn't, it writes the error text to the log as `SKIPPED` and leaves the existing rows alone. *(Demo test: `test_api_error_keeps_existing_rows_and_logs_skip`)*

**The run stops halfway** (network drop, gateway offline). Each course is written in its own transaction, delete and insert together. Courses that finished stay committed, the course that failed keeps yesterday's data, and the next run catches up. *(`test_failure_mid_run_leaves_course_untouched`)*

**Running the flow twice.** My first row-by-row version appended on every run, and enrolments grew to over 51,000 rows. Replacing each course's slice makes every run idempotent. *(`test_rerun_is_idempotent`)*

**Ungraded items.** It is easy to turn an empty grade into a 0 by accident. Empty grades stay NULL, so "not graded" and "scored zero" stay different. *(`test_ungraded_items_stay_null_not_zero`)*

**Smaller ones:**
- Moodle's front-page "course" (id 1) is filtered out.
- A strict Parse JSON schema failed when a quiz returned a decimal where an integer was declared, so I relaxed the schema for fields the pipeline doesn't use.
- Courses that are deleted and recreated in Moodle get new ids. The old rows then linger, because the course upsert never deletes. I identified 11 of them and proposed a `WHEN NOT MATCHED BY SOURCE` clean-up.

**Grades missing from the API.** The API returned fewer grades than the Moodle interface showed. I traced it to section-level access restrictions hiding grade items from the service account. Granting the capability to ignore availability restrictions fixed it, and I confirmed the fix on two courses.

## How I checked the data

1. **Row counts per course match the source.** For every course, rows in SQL equal the items the API returned. The demo has the same check as tests.
2. **Nothing stale survives a run.** For each table, rows stamped during the run should equal total rows:

   ```sql
   SELECT COUNT(*) AS TotalRows,
          SUM(CASE WHEN LoadedAt >= @RunStart THEN 1 ELSE 0 END) AS ThisRun
   FROM dbo.MoodleEnrolments;
   ```

3. **Comparison with the old method.** Grade items came to 17,964 against roughly 18,000 from the old Power Query load. Survey responses were 143,221 against 141,218.
4. **A per-course health report.** It shows whether each course has enrolments, has grades, or was skipped. In one check, every broken current course turned out to be one with the gradebook error. That pointed straight at the cause.
