"""Local development collector. No client-controlled log messages or paths."""
from collections import deque
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import uuid4
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

class BrowserEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["API_ERROR", "NETWORK_ERROR", "JS_ERROR", "UNHANDLED_REJECTION"]
    trace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

def register_browser_collector(app, sink, *, enabled, production=False, origins=()):
    if not enabled:
        return
    quota = deque()
    lock = Lock()

    @app.post("/api/v1/telemetry/browser", status_code=202)
    def report(event: BrowserEvent, request: Request):
        if not production and (not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient")):
            raise HTTPException(404, "Not found")
        permitted = origins if production else ("http://127.0.0.1:5173", "http://localhost:5173", *origins)
        if request.headers.get("origin") not in permitted:
            raise HTTPException(403, "Origin not permitted")
        with lock:
            now = monotonic()
            while quota and now - quota[0] >= 60:
                quota.popleft()
            if len(quota) >= 60:
                raise HTTPException(429, "Collector rate limit")
            quota.append(now)
        route, method, status = "/", "OTHER", None
        trace = uuid4().hex
        if event.kind == "API_ERROR":
            if not event.trace_id:
                raise HTTPException(422, "API trace required")
            match = sink.claim_error(event.trace_id)
            if not match:
                raise HTTPException(409, "Unknown, expired or already reported trace")
            route, method, status = match
            trace = event.trace_id
        elif event.trace_id is not None:
            raise HTTPException(422, "Unexpected trace")
        messages = {
            "API_ERROR": "TanStack Query request failed.",
            "NETWORK_ERROR": "Browser request failed without a readable HTTP response.",
            "JS_ERROR": "Uncaught browser JavaScript exception.",
            "UNHANDLED_REJECTION": "Unhandled browser promise rejection.",
        }
        sink.emit(trace_id=trace, component="browser", service="frontend", level="ERROR" if status is None or status >= 500 else "WARNING", code=event.kind, message=messages[event.kind], method=method, route=route, status=status, duration_ms=0, event_type="browser_error")
        return {"accepted": True, "trace_id": trace}
