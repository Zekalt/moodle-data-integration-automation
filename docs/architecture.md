# Architecture

## Before: Power BI called the LMS directly

```mermaid
flowchart LR
    PBI[Power BI refresh<br/>Power Query M] -- "REST call on every refresh<br/>(from the office IP)" --> M[(Moodle LMS<br/>web services)]
    M -. "blocked twice by the host's<br/>security layer" .-> PBI
```

Problems with this design:
- Every manual or scheduled refresh hit the LMS API from the office network. The hosting security layer blocked that IP twice, and no Power Query change can work around a network-edge block.
- No history was kept. Each refresh replaced everything in memory.
- Large tables (survey responses) timed out or came back incomplete.

## After: scheduled extract-and-load into SQL Server, Power BI only visualises

```mermaid
flowchart LR
    subgraph Cloud[Microsoft cloud]
        PA[Power Automate cloud flow<br/>Recurrence trigger, daily]
    end
    subgraph LMS[LMS host]
        M[(Moodle web-service API<br/>read-only service account)]
    end
    subgraph OnPrem[Office network]
        GW[On-premises data gateway]
        SQL[(SQL Server<br/>one table per Moodle function<br/>+ ETL_Log + views)]
    end
    PBI[Power BI dataset<br/>scheduled refresh via gateway]

    PA -- "1. HTTP GET (cloud IP, not the office IP)" --> M
    M -- "JSON" --> PA
    PA -- "2. Execute stored procedure<br/>(one call per course per table)" --> GW
    GW --> SQL
    SQL -- "3. views: term, active enrolments, staff" --> PBI
```

Verified in the original environment:
- The cloud flow's outbound IP was not affected by the block on the office IP (tested with a site-info call).
- Raw SQL queries are not supported through the gateway, but `Execute stored procedure (V2)` is. That is why every load step is a stored procedure.
- Windows authentication through the gateway failed (401), so the connection uses a dedicated SQL login with rights on that one database only.

## Data flow (one run)

```mermaid
sequenceDiagram
    participant T as Recurrence trigger
    participant F as Flow
    participant API as Moodle API
    participant DB as SQL Server
    T->>F: start (daily)
    F->>API: core_course_get_courses_by_field
    API-->>F: course list
    F->>DB: usp_BulkUpsert_Courses(@json)   (MERGE, skips front-page id 1)
    loop each course (concurrency 5)
        F->>API: enrolled users / grade items / assignments / quizzes / feedback ...
        API-->>F: JSON array, or an error object
        F->>DB: usp_BulkReplace_<Table>(@CourseId, @json)
        Note over DB: array -> DELETE course slice + INSERT FROM OPENJSON<br/>error object -> log SKIPPED, keep old rows
    end
```

A second, separate flow loads course and activity completion. It reads its work list from a SQL view of active enrolments in current courses, then calls the API per enrolment.

## Component responsibilities

| Component | Responsibility | Deliberately not its job |
|---|---|---|
| Power Automate flow | Scheduling, API calls, looping, passing JSON to SQL | Business logic, transformations beyond picking the right array |
| Stored procedures | Replace one course's slice atomically, flatten nested JSON, convert epochs, guard against error payloads, write the log | Decide which courses to load |
| SQL views | Business rules: term parsing from short names, current/previous term, active-enrolment scope, staff detection | Store data |
| ETL_Log table | Audit trail of OK / SKIPPED steps with the API's error text | Send alerts |
| Power BI | Relationships, DAX measures, visuals, scheduled refresh from SQL | Call the LMS |

## Design decisions and trade-offs

| Decision | Why | Trade-off accepted |
|---|---|---|
| Single `dbo` layer, no staging/medallion | Small data volume, one maintainer; simpler to support | Raw API history is not kept separately |
| Full replace per course, not incremental | Moodle functions don't expose reliable change dates for all objects; replace is simple and idempotent | More API calls than an incremental design |
| Bulk JSON into a stored procedure instead of row-by-row inserts | One round trip per course instead of tens of thousands per run | Logic now lives partly in SQL, needs SQL skills to maintain |
| Start with a workstation-hosted gateway | Delivery didn't have to wait for a server | The host must stay awake during runs; a server is the long-term home |
| No foreign keys | Tables are reloaded independently; FKs would force load ordering | Integrity is checked in views and reports instead |

## Measured in the original environment

From flow run history and SQL row counts during the build:

| Measure | Value |
|---|---|
| First complete run, row-by-row inserts | 4 h 26 min |
| First clean run after switching to bulk stored procedures | 40 min |
| Same flow with loop concurrency set to 5 | 12 min 32 s |
| Completion flow (separate, active courses only) | about 8 min |
| Enrolment rows before the fix (duplicates from re-runs) and after | 51,242 and 10,154 |
| Survey response rows: row-by-row flow (stalled) and bulk load | 25,288 and 143,221 (the old Power Query load returned 141,218) |

Run times went up later as data volumes grew, so treat these as build-time figures.
