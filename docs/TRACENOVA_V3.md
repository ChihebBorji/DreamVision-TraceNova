# TraceNova V3 — backend error tracking

Development-only, single Uvicorn worker. Existing DreamVision API and database schema preserved.
`logs/tracenova.jsonl` is UTF-8 JSON Lines; rotation at 5 MiB with five backups (~30 MiB maximum, not a guaranteed multi-day retention). Logs use UTC and server-generated trace IDs returned in `X-Trace-ID`. No request bodies, headers, query parameters, raw unknown paths or exception strings are logged. Access logs should be disabled for the demo to avoid logging raw request URLs. Application logs are local files, not yet Loki.

Start from project root in PowerShell:

```
$env:TRACENOVA_ENV = 'development'
$env:TRACENOVA_DEMO = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

`POST /api/v1/demo/sql-error` intentionally violates the existing SQLite CHECK constraint (simulated must equal 1). The failed transaction is rolled back. Expect 500 with a trace ID and two ERROR events: database `SQL_CONSTRAINT_VIOLATION`, API `HTTP_500`. The demo route is absent by default and in production; never expose a demo-enabled server through a proxy. Remove demo flag and restart after demonstration. A 422 or 404 is logged as WARNING. The collector frontend will become the third layer in V4. The current route uses a general safe message rather than logging exception text. No external API is needed.

The JSONL format is intended for Alloy/Loki in V5. Multi-process logging, durable retention policy, auth-protected log search, and frontend ingestion are not implemented yet. Do not expose this development server publicly.
