# Security and permissions

The pipeline handles student records, so access was kept narrow at every step.

- **LMS access.** A dedicated web-service account with its own service. Only the functions the pipeline uses are enabled, and I added capabilities one at a time as each new function needed them.
- **API token.** It lives in the flow's connection, never in code or documentation. Flow exports and screenshots that show it are treated as secrets.
- **Database login.** A dedicated SQL login with rights on the pipeline's database only, never a server-level account. Best practice is to go further and grant only execute on the procedures and read on the views.
- **Reporting.** Personal data stays in the internal database and the access-controlled Power BI workspace. Row-level security for course coordinators is the natural next step.

This repo needs no secrets at all. If you adapt the code to a real API, read the token from an environment variable and keep `.env` files out of git:

```python
import os
token = os.environ["LMS_TOKEN"]
```
