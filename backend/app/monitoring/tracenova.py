"""TraceNova V3: structured, bounded, local JSONL logging (one API worker)."""
import json
from collections import OrderedDict
from threading import Lock
from time import monotonic
import logging
import os
import sqlite3
try:
    import psycopg
    PG_INTEGRITY = (psycopg.IntegrityError,)
    PG_ERROR = (psycopg.Error,)
except ImportError:
    PG_INTEGRITY = PG_ERROR = ()
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse


class EventSink:
    def __init__(self, path: Path, *, cloud_write=False):
        self.path = Path(path)
        self.handler = None
        self.cloud = None
        if cloud_write:
            from backend.app.monitoring.cloud_writer import CloudWriter
            self.cloud = CloudWriter()
        self.recent_errors = OrderedDict()
        self.recent_lock = Lock()
        # Initialize per application; never log bodies, headers, query strings or SQL.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handler = RotatingFileHandler(self.path, maxBytes=5 * 1024 * 1024,
                                           backupCount=5, encoding="utf-8", delay=True)
        self.handler.setFormatter(logging.Formatter("%(message)s"))
        # Avoid logging a raw record on I/O failure.
        self.handler.handleError = lambda record: print(
            "TraceNova: log write failed", file=sys.stderr)

    def emit(self, *, trace_id, component, level, code, message, method,
             route, status, duration_ms, event_type, service="backend"):
        event = {
            "schema_version": 1,
            "event_id": uuid4().hex,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "project": "dreamvision",
            "environment": "production" if os.getenv("TRACENOVA_ENV") == "production" else "development",
            "service": service,
            "component": component,
            "level": level,
            "error_code": code,
            "message": message,
            "event_type": event_type,
            "trace_id": trace_id,
            "method": method,
            "route": route,
            "http_status": status,
            "duration_ms": round(duration_ms, 2),
        }
        if service == "backend" and component == "api" and status is not None and status >= 400:
            with self.recent_lock:
                self.recent_errors[trace_id] = (monotonic(), route, method, status, False)
                while len(self.recent_errors) > 2048:
                    self.recent_errors.popitem(last=False)
        record = logging.LogRecord("tracenova", logging.INFO, "", 0,
                                   json.dumps(event, ensure_ascii=False), (), None)
        try:
            self.handler.handle(record)
        except Exception:
            print("TraceNova: log write failed", file=sys.stderr)

        if self.cloud:
            self.cloud.submit(event)

    def claim_error(self, trace_id):
        # Accept only a recent server-generated error trace, once.
        with self.recent_lock:
            row = self.recent_errors.get(trace_id)
            if not row or monotonic() - row[0] > 300 or row[4]:
                return None
            self.recent_errors[trace_id] = (*row[:4], True)
            return row[1:4]

    def close(self):
        if self.cloud:
            self.cloud.close()
        if self.handler:
            self.handler.close()


class TraceMiddleware:
    def __init__(self, app, sink: EventSink):
        self.app = app
        self.sink = sink

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace_id = uuid4().hex  # never trust arbitrary client IDs
        scope.setdefault("state", {})["trace_id"] = trace_id
        start = perf_counter()
        status = None
        failed = False
        method = scope.get("method", "UNKNOWN")
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
            method = "OTHER"

        def emit(component, level, code, message, event_type, http_status):
            route = getattr(scope.get("route"), "path", None) or "<unmatched>"
            self.sink.emit(trace_id=trace_id, component=component, level=level,
                           code=code, message=message, method=method, route=route,
                           status=http_status, duration_ms=(perf_counter()-start)*1000,
                           event_type=event_type)

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Trace-ID"] = trace_id
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
        except Exception as exc:
            failed = True
            if isinstance(exc, PG_INTEGRITY):
                code, detail, component = "SQL_CONSTRAINT_VIOLATION", "PostgreSQL rejected a write: integrity constraint violated.", "database"
            elif isinstance(exc, PG_ERROR):
                code, detail, component = "SQL_OPERATION_FAILED", "PostgreSQL operation failed.", "database"
            elif isinstance(exc, sqlite3.IntegrityError):
                code, detail, component = "SQL_CONSTRAINT_VIOLATION", "SQLite rejected a write: integrity constraint violated.", "database"
            elif isinstance(exc, sqlite3.OperationalError):
                # Distinguish known lock condition without exposing raw exception content.
                sqlite_code = getattr(exc, "sqlite_errorcode", 0) or 0
                if (sqlite_code & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    code, detail = "SQL_DATABASE_BUSY", "SQLite database is busy or locked."
                else:
                    code, detail = "SQL_OPERATION_FAILED", "SQLite operation failed."
                component = "database"
            elif isinstance(exc, sqlite3.Error):
                code, detail, component = "SQL_ERROR", "SQLite database error.", "database"
            else:
                code, detail, component = "UNHANDLED_EXCEPTION", "Unhandled application exception.", "application"
            emit(component, "ERROR", code, detail, "exception", 500 if status is None else status)
            if status is not None:
                # Cannot change an already-started response.
                raise
            await JSONResponse({"detail": "Internal server error", "trace_id": trace_id},
                               status_code=500)(scope, receive, traced_send)
        finally:
            if status is not None:
                level = "ERROR" if status >= 500 or failed else "WARNING" if status >= 400 else "INFO"
                code = f"HTTP_{status}" if status >= 400 else "HTTP_RESPONSE"
                if failed and status < 500:
                    code = "HTTP_STREAM_FAILED"
                detail = f"HTTP response {status}." if not failed else f"HTTP request failed (response {status})."
                if status == 422:
                    detail = "HTTP 422: request validation failed."
                elif status == 404:
                    detail = "HTTP 404: resource or route not found."
                emit("api", level, code, detail, "http_request", status)
