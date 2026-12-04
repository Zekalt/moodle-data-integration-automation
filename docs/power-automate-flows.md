# Power Automate flow design

The original flows are not exported here. Flow packages contain the API token in the HTTP actions, so they are treated as secrets. This page describes the design in words.

## Flow 1: main LMS extract (daily)

| Step | Action | Notes |
|---|---|---|
| Trigger | Recurrence, daily (Sydney time) | Started as a manual trigger during the build, then switched to a schedule after a full clean run |
| 1 | HTTP GET `core_course_get_courses_by_field` | Token passed as a query parameter from the connection, never typed into code |
| 2 | Parse JSON | Schema kept loose (no `required` fields, loosely typed numbers); see the error-handling notes |
| 3 | Execute stored procedure: upsert courses | One call with the whole array |
| 4 | Apply to each course | Concurrency on, degree of parallelism 5 |
| 4.x | Per course: HTTP → Parse JSON → Execute stored procedure | Repeated for enrolments and roles, grade items, assignments, submissions, quizzes, course modules, feedback, feedback responses, assignment grades |

Expression used to pass a course's array to SQL, with a fallback and the error guard:

```
if(
  empty(body('Get_grades')?['exception']),
  string(coalesce(body('Get_grades')?['usergrades'], json('[]'))),
  string(body('Get_grades'))          // pass the error object so SQL logs SKIPPED
)
```

A screenshot of the real flow is in the [README](../README.md#the-real-flow).

## Flow 2: completion extract (daily)

| Step | Action |
|---|---|
| Trigger | Recurrence, daily, after Flow 1 |
| 1 | SQL `Get rows (V2)` from a view of active enrolments in current courses (pagination on) |
| 2 | Apply to each (parallelism 5): HTTP course completion → stored procedure; HTTP activity completion → stored procedure |

The completion functions need one call per user per course. Putting them inside Flow 1 would have turned a run of under 10 minutes into several hours. So they got their own flow, limited by a view to courses that have started and ended no more than 30 days ago.

## Lessons from the build

These are real problems hit and fixed during the build:

1. **Empty-array literal.** `createArray()` with no arguments fails at runtime, and the failure only shows up once the fallback actually fires. Use `json('[]')`, and `json('{}')` for an empty object.
2. **Action internal names.** The new designer can add a leading space to a typed action name, which becomes `_Name` internally. `runAfter` and `body('...')` then break. Check the Code view.
3. **SharePoint/SQL choice values** arrive as objects. Compare `Field/Value`, not `Field`.
4. **URI with query string plus a Queries table:** when both are set, the URI's own query string is dropped. Build the full URI with `concat()` when you need repeated parameters (`assignmentids[]=…`).
5. **Gateway host sleep.** On a laptop with Modern Standby, locking the screen drops the network and the gateway goes offline mid-run. Data stays consistent because of per-course transactions, but the run fails. The long-term fix is a server-hosted gateway.
