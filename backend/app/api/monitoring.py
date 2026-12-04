
import hmac
import json
import os
import time
from collections import Counter, defaultdict
from typing import Literal

import httpx
from fastapi import (
    APIRouter, Depends, Header,
    HTTPException, Query, Request
)

BASE = '{job="tracenova"}'
MAX_EVENTS = 5000

RULES = {
    "SQL_CONSTRAINT_VIOLATION": {
        "title": "Database constraint violation",
        "severity": "HIGH",
        "cause": "A database write violated an integrity constraint.",
        "recommendations": [
            "Inspect the database constraints.",
            "Validate data before insertion.",
            "Check transaction rollback.",
            "Return a controlled application error."
        ]
    },
    "HTTP_500": {
        "title": "Internal server error",
        "severity": "HIGH",
        "cause": "An unhandled backend failure occurred.",
        "recommendations": [
            "Inspect correlated backend logs.",
            "Check database and service availability.",
            "Add controlled exception handling."
        ]
    },
    "API_ERROR": {
        "title": "Frontend API request failure",
        "severity": "MEDIUM",
        "cause": "The frontend received an unsuccessful API response.",
        "recommendations": [
            "Inspect the correlated backend response.",
            "Check the request payload.",
            "Display a controlled error message."
        ]
    },
    "NETWORK_ERROR": {
        "title": "Network connectivity failure",
        "severity": "MEDIUM",
        "cause": "The client may have lost network connectivity.",
        "recommendations": [
            "Check network availability.",
            "Verify the API endpoint.",
            "Apply bounded retries."
        ]
    },
    "JS_ERROR": {
        "title": "JavaScript runtime failure",
        "severity": "MEDIUM",
        "cause": "A browser runtime exception was reported.",
        "recommendations": [
            "Inspect the frontend component.",
            "Validate application state.",
            "Add appropriate error boundaries."
        ]
    }
}


def authorize(
    request: Request,
    authorization: str | None = Header(default=None)
):
    token = os.getenv("TRACENOVA_ADMIN_TOKEN", "")

    if token:
        supplied = authorization or ""
        if not hmac.compare_digest(
            supplied.encode(),
            ("Bearer " + token).encode()
        ):
            raise HTTPException(401, "Unauthorized")
        return

    local = (
        request.client is not None
        and request.client.host in {
            "127.0.0.1", "::1"
        }
    )

    development = (
        os.getenv(
            "TRACENOVA_ENV", "development"
        ) == "development"
        and not os.getenv("RENDER")
    )

    if not (local and development):
        raise HTTPException(
            503, "Monitoring authentication not configured"
        )


router = APIRouter(
    prefix="/api/v1/monitoring",
    tags=["TraceNova Monitoring"],
    dependencies=[Depends(authorize)]
)


def fetch_events(
    hours=24,
    limit=MAX_EVENTS,
    trace_id=None,
    level=None,
    component=None
):
    url = os.getenv(
        "TRACENOVA_LOKI_URL",
        "http://127.0.0.1:3310"
    ).rstrip("/")

    user = os.getenv("TRACENOVA_LOKI_USER")
    token = os.getenv("TRACENOVA_LOKI_TOKEN")

    auth = (user, token) if user and token else None

    query = BASE

    if level or component:
        selector = ['job="tracenova"']

        if level:
            selector.append(
                "level=" + json.dumps(level)
            )

        if component:
            selector.append(
                "component=" + json.dumps(component)
            )

        query = "{" + ",".join(selector) + "}"

    if trace_id:
        query += (
            " | json | trace_id="
            + json.dumps(trace_id)
        )

    now = time.time_ns()

    try:
        with httpx.Client(
            timeout=15,
            trust_env=False,
            auth=auth
        ) as client:

            response = client.get(
                url + "/loki/api/v1/query_range",
                params={
                    "query": query,
                    "start": str(
                        now - hours * 3600 * 10**9
                    ),
                    "end": str(now),
                    "limit": limit,
                    "direction": "backward"
                }
            )

            response.raise_for_status()
            payload = response.json()

            if payload.get("status") != "success":
                raise ValueError("Loki query failed")

            streams = payload["data"]["result"]

    except (
        httpx.HTTPError, ValueError,
        KeyError, TypeError
    ) as exc:
        import sys
        status = (
            exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError)
            else "N/A"
        )
        print(
            f"TRACENOVA_LOKI_READ_FAILED "
            f"type={type(exc).__name__} "
            f"status={status}",
            file=sys.stderr,
            flush=True
        )
        raise HTTPException(
            503, "Log storage unavailable"
        )

    entries = []
    raw_count = 0
    seen = set()

    allowed = {
        "schema_version", "event_id",
        "timestamp", "project", "environment",
        "service", "component", "level",
        "error_code", "message", "event_type",
        "trace_id", "method", "route",
        "http_status", "duration_ms"
    }

    for stream in streams:
        for ts, line in stream["values"]:

            raw_count += 1

            try:
                event = json.loads(line)
            except ValueError:
                continue

            if not isinstance(event, dict):
                continue

            eid = event.get("event_id")

            if not eid or eid in seen:
                continue

            seen.add(eid)

            item = {
                key: value
                for key, value in event.items()
                if key in allowed
            }

            entries.append((int(ts), item))

    entries.sort(
        key=lambda entry: entry[0],
        reverse=True
    )

    return {
        "events": [event for _, event in entries],
        "truncated": raw_count >= limit
    }


def build_incident(events):

    ordered = sorted(
        events,
        key=lambda e: e.get("timestamp", "")
    )

    errors = [
        e for e in ordered
        if e.get("level") == "ERROR"
    ]

    if not errors:
        return None

    priority = {
        "SQL_CONSTRAINT_VIOLATION": 0,
        "HTTP_500": 1,
        "API_ERROR": 2
    }

    root = min(
        errors,
        key=lambda e: priority.get(
            e.get("error_code"), 3
        )
    )

    code = root.get("error_code", "UNKNOWN")

    rule = RULES.get(code, {
        "title": code,
        "severity": "MEDIUM",
        "cause": "Further investigation is required.",
        "recommendations": [
            "Inspect the correlated logs.",
            "Identify the earliest relevant failure."
        ]
    })

    components = sorted({
        e.get("component", "unknown")
        for e in errors
    })

    return {
        "id": root["trace_id"],
        "trace_id": root["trace_id"],
        "title": rule["title"],
        "severity": rule["severity"],
        "status": "DETECTED",
        "first_seen": errors[0]["timestamp"],
        "last_seen": errors[-1]["timestamp"],
        "error_count": len(errors),
        "components": components,
        "component_count": len(components),
        "root_error_code": code,
        "root_component": root.get("component"),
        "probable_cause": rule["cause"],
        "recommendations": rule["recommendations"],
        "diagnosis_type": "rule_based",
        "events": ordered
    }


@router.get("/overview")
def overview(
    hours: int = Query(24, ge=1, le=168)
):
    data = fetch_events(hours=hours)
    events = data["events"]

    levels = Counter(
        e.get("level", "UNKNOWN") for e in events
    )

    errors = [
        e for e in events
        if e.get("level") == "ERROR"
    ]

    components = Counter(
        e.get("component", "unknown")
        for e in errors
    )

    codes = Counter(
        e.get("error_code", "UNKNOWN")
        for e in errors
    )

    incident_ids = {
        e["trace_id"]
        for e in errors
        if e.get("trace_id")
    }

    activity = defaultdict(Counter)

    for event in events:
        timestamp = event.get("timestamp", "")
        if timestamp:
            bucket = timestamp[:13] + ":00:00Z"
            activity[bucket][
                event.get("level", "UNKNOWN")
            ] += 1

    return {
        "total_events": len(events),
        "total_errors": levels["ERROR"],
        "total_warnings": levels["WARNING"],
        "total_info": levels["INFO"],
        "incident_count": len(incident_ids),
        "error_event_rate": round(
            len(errors) / len(events) * 100, 2
        ) if events else 0,
        "severity_distribution": dict(levels),
        "errors_by_component": dict(components),
        "top_error_codes": [
            {"code": code, "count": count}
            for code, count in codes.most_common(10)
        ],
        "activity": [
            {"timestamp": ts, **dict(values)}
            for ts, values in sorted(activity.items())
        ],
        "recent_errors": errors[:10],
        "hours": hours,
        "truncated": data["truncated"]
    }


@router.get("/logs")
def logs(
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=5000),
    level: Literal[
        "INFO", "WARNING", "ERROR"
    ] | None = None,
    component: Literal[
        "api", "database", "browser"
    ] | None = None,
    search: str = Query("", max_length=200)
):
    data = fetch_events(
        hours=hours,
        level=level,
        component=component
    )

    events = data["events"]

    if search:
        term = search.casefold()

        events = [
            e for e in events
            if term in json.dumps(e).casefold()
        ]

    return {
        "items": events[offset:offset + limit],
        "total": len(events),
        "offset": offset,
        "limit": limit,
        "truncated": data["truncated"]
    }


def get_trace_events(trace_id):

    import re

    if not re.fullmatch(r"[a-f0-9]{32}", trace_id):
        raise HTTPException(422, "Invalid trace ID")

    data = fetch_events(
        hours=168,
        trace_id=trace_id
    )

    if not data["events"]:
        raise HTTPException(404, "Trace not found")

    return data


@router.get("/traces/{trace_id}")
def trace_details(trace_id: str):

    data = get_trace_events(trace_id)

    events = sorted(
        data["events"],
        key=lambda e: e.get("timestamp", "")
    )

    return {
        "trace_id": trace_id,
        "event_count": len(events),
        "events": events,
        "diagnosis": build_incident(events),
        "truncated": data["truncated"]
    }


@router.get("/incidents")
def incidents(
    hours: int = Query(24, ge=1, le=168)
):
    data = fetch_events(hours=hours)

    groups = defaultdict(list)

    for event in data["events"]:

        trace = event.get("trace_id")

        if trace:
            groups[trace].append(event)

    items = []

    for events in groups.values():

        incident = build_incident(events)

        if incident:
            items.append(incident)

    items.sort(
        key=lambda e: e["last_seen"],
        reverse=True
    )

    return {
        "items": items,
        "total": len(items),
        "truncated": data["truncated"]
    }


@router.get("/incidents/{trace_id}")
def incident_details(trace_id: str):

    data = get_trace_events(trace_id)
    incident = build_incident(data["events"])

    if not incident:
        raise HTTPException(404, "Incident not found")

    incident["truncated"] = data["truncated"]

    return incident
