# LMS data pipeline: Moodle to SQL Server to Power BI

A scheduled pipeline that pulls data from the Moodle API with Power Automate, loads it into SQL Server through stored procedures, and lets Power BI read from SQL instead of calling the API itself.

*I built the original in 2026 as a data analyst at a Sydney higher-education provider. That system and its data are confidential, so this repo describes the design and includes a small working copy that runs against a simulated Moodle API with made-up data.*

## Why it was needed

Our academic dashboards needed LMS data: enrolments, grades, assessments, quizzes, course surveys and completion. Power BI was calling the Moodle web services directly on every refresh, which caused three problems:

1. The LMS host's security layer blocked the office IP address twice. Refreshes failed, and there is nothing you can change in Power Query to get past a block like that.
2. Nothing was stored, so there was no history.
3. The biggest table (survey responses) kept timing out and coming back incomplete.
4. Even when the connection worked, it was fragile. A refresh that ran fine one day could fail the next without any change on our side, and editing the queries in Power Query was unreliable: a change would sometimes work and sometimes break the refresh.

So I stopped Power BI from talking to the LMS at all. Power Automate does the calling on a schedule, SQL Server keeps the data, and Power BI reads from SQL, which is fast and always there.

## What I built

The new design separates the jobs. Power Automate extracts on a schedule, SQL Server stores the data and holds the business rules, and Power BI only visualises.

- A SQL Server database with one table per Moodle function, a log table, and views for the business rules: term parsing, current and previous term, active enrolments, and staff detection.
- An on-premises data gateway so the cloud flow can write to SQL. Windows authentication failed through the gateway, so I set up a dedicated SQL login for it.
- A bulk-load stored procedure for each target table. The flow sends one course's whole JSON array in a single call, and the procedure replaces that course's rows in one transaction. My first version inserted every row separately, which was far too slow.
- A second flow for course and activity completion. It is limited by a SQL view to active courses, because those functions need one call per student.
- A guard for bad responses. When Moodle returns an error instead of data, the step is logged as skipped and the existing rows are kept. Without it, an error would have quietly deleted a course's grades.

I also traced why some grades were missing from the API: section-level access restrictions were hiding them from the service account. A capability change fixed it, and I confirmed the fix on two courses.

## Results

These are measured from flow run history and SQL row counts during the build:

| | Before | After |
|---|---|---|
| Full load time | 4 h 26 min (row by row) | 40 min with bulk procedures, then 12 min 32 s with five courses in parallel |
| Enrolment rows after repeated runs | 51,242 (duplicates) | 10,154 (the true count) |
| Survey responses loaded | stalled at 25,288 | 143,221 |
| Blocked by the office IP | yes | no, the cloud flow's IP isn't affected |

Run times went up later as data volumes grew, so these are build-time figures. I haven't quoted time saved for staff because nobody measured it.

## How it works

```mermaid
flowchart LR
    PA[Power Automate<br/>daily schedule] -- HTTP --> M[(Moodle API)]
    M -- JSON --> PA
    PA -- "one stored procedure call per course" --> GW[Data gateway] --> SQL[(SQL Server<br/>tables, views, log)]
    SQL --> PBI[Power BI]
```

### The real flow

This is the main flow as I built it in Power Automate, in three parts. It holds no data, only the steps.

![Moodle to SQL Server flow in Power Automate](screenshots/moodle_to_sql_flow.png)

Reading it from the top:
- Get the course list, drop course 1 (Moodle's site front page, not a real course) and upsert all courses in one stored procedure call.
- Loop over the courses, five at a time. Inside the loop every Moodle function follows the same three steps: an HTTP call, Parse JSON, and one stored procedure call that replaces that course's rows.
- Assignments, quizzes and feedback surveys need a second loop, because their details come per assignment, per quiz or per survey. Submissions go four loops deep: course, assignment course, assignment, submission set.

### The flow code

[flows/lms_main_extract.json](flows/lms_main_extract.json) is the full definition of this flow. I replaced the action names, the LMS address, the token, the connection and the database object names with generic ones, and kept everything else as it runs: the loops, the run order, the expressions and the Moodle web service calls. [flows/lms_main_extract.md](flows/lms_main_extract.md) shows the step tree, generated from the JSON by `src/flow_summary.py`.

| Measure | Count |
|---|---|
| Actions | 41 |
| Loops | 6 (up to 4 deep) |
| Moodle web service calls | 11 |
| Stored procedure calls | 12 |

A few expressions that do the real work:

```text
# drop Moodle's site front page (course id 1) before looping
@not(equals(item()?['id'], 1))

# send a whole JSON array to SQL in one parameter, never null
@string(coalesce(items('For_each_assignment_course')?['assignments'], json('[]')))

# bad-response guard: if Moodle returns an error object, pass it through so the
# procedure logs the course as skipped and keeps yesterday's rows
@if(empty(body('Parse_grade_items')?['exception']),
    string(coalesce(body('Parse_grade_items')?['usergrades'], json('[]'))),
    string(body('Parse_grade_items')))

# one grades call per course instead of one per assignment
@concat(parameters('LmsBaseUrl'), '/webservice/rest/server.php?wstoken=', parameters('LmsToken'),
        '&wsfunction=mod_assign_get_grades&moodlewsrestformat=json&',
        join(body('Build_assignment_id_list'), '&'))
```

More detail in `docs/`:
- [architecture.md](docs/architecture.md): before and after, the run sequence, design trade-offs
- [power-automate-flows.md](docs/power-automate-flows.md): flow steps, the key expressions, things I learned the hard way
- [error-handling-and-validation.md](docs/error-handling-and-validation.md): failure cases and how the data was reconciled
- [security.md](docs/security.md): credentials and permissions

## Try the demo

You need Python 3.10 or later. There are no extra packages.

```bash
python src/run_demo.py
python -m unittest discover -s tests -v
```

`run_demo.py` runs the pipeline twice against the simulated API and shows that the second run creates no duplicates. The demo uses SQLite: `json_each` plays the part of `OPENJSON`, and each Python function stands in for a stored procedure. `sql/tsql_reference/` has the same pattern written in T-SQL. I haven't run that file in this repo.

The fifteen tests cover the things that went wrong or nearly went wrong in the real build, plus the published flow file:
- re-runs don't duplicate rows
- row counts per course match what the API returned
- an API error doesn't wipe existing data
- a crash halfway through leaves earlier courses intact
- ungraded items stay empty instead of turning into zeros
- the flow file parses, has the expected loops and calls, and holds no tokens, IDs or email addresses

## What I'd do next

- Host the gateway on an always-on server and add a failure alert email
- Apply the bad-response guard to every procedure, not just the grade loads
- Give the SQL login execute and read rights only
- Switch the largest tables to incremental loads if volumes keep growing
