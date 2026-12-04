from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4
import sqlite3
import os
import hmac
from fastapi.middleware.cors import CORSMiddleware

from backend.app.monitoring.tracenova import EventSink, TraceMiddleware
from backend.app.monitoring.browser import register_browser_collector

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database" / "schema.sql"
DEFAULT_DB = ROOT / "data" / "dreamvision.sqlite3"


class DreamRequest(BaseModel):
    theme: Literal["space", "nature", "future", "ocean"]


def create_app(db_path: Path = DEFAULT_DB, *, log_path: Path | None = None,
               demo_enabled: bool | None = None):
    db_path = Path(db_path)
    if log_path is None:
        log_path = (ROOT / "logs" / "tracenova.jsonl" if db_path == DEFAULT_DB
                    else db_path.parent / "tracenova.jsonl")
    demo_enabled = (os.getenv("TRACENOVA_DEMO") == "1" if demo_enabled is None
                    else demo_enabled)
    production = os.getenv("TRACENOVA_ENV") == "production"
    database_url = os.getenv("DATABASE_URL", "") if db_path == DEFAULT_DB else ""
    cloud_write = db_path == DEFAULT_DB and os.getenv("TRACENOVA_CLOUD_WRITE") == "1"
    origins = [x.strip().rstrip("/") for x in os.getenv("TRACENOVA_ALLOWED_ORIGINS", "").split(",") if x.strip()]
    if production and os.getenv("RENDER") and db_path == DEFAULT_DB:
        if not database_url or not cloud_write or not os.getenv("TRACENOVA_ADMIN_TOKEN"):
            raise RuntimeError("Missing Render production configuration")
    sink = EventSink(log_path, cloud_write=cloud_write)

    @asynccontextmanager
    async def lifespan(app):
        db_path.parent.mkdir(parents=True, exist_ok=True)

        if database_url:
            with closing(connect()) as conn:
                # The portable DDL contains no user-supplied SQL.
                for statement in SCHEMA.read_text(encoding="utf-8").split(";"):
                    if statement.strip() and not statement.strip().upper().startswith("PRAGMA"):
                        conn.execute(statement)
                conn.commit()
        else:
            with closing(sqlite3.connect(db_path)) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(SCHEMA.read_text(encoding="utf-8"))
                conn.commit()

        try:
            yield
        finally:
            sink.close()

    app = FastAPI(
        title="DreamVision 2046 API",
        description="Fictional dream simulation and innovation museum",
        version="1.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(TraceMiddleware, sink=sink)
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins,
                           allow_methods=["GET", "POST", "OPTIONS"],
                           allow_headers=["Content-Type", "Authorization"],
                           expose_headers=["X-Trace-ID"])
    register_browser_collector(app, sink,
        enabled=(demo_enabled and not production) or (production and bool(origins)),
        production=production, origins=origins)

    def connect():
        if database_url:
            import psycopg
            from psycopg.rows import dict_row
            return psycopg.connect(database_url, connect_timeout=10, row_factory=dict_row)
        conn = sqlite3.connect(db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @app.get("/api/v1/health")
    def health():
        with closing(connect()) as conn:
            conn.execute("SELECT 1").fetchone()

        return {
            "status": "ok",
            "service": "dreamvision",
            "version": "1.2.0",
            "database": "connected",
        }

    @app.get("/api/v1/dreams")
    def list_dreams():
        with closing(connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM dreams ORDER BY created_at DESC"
            ).fetchall()

        return [dict(row) for row in rows]

    @app.post("/api/v1/dreams", status_code=201)
    def create_dream(request: DreamRequest):

        themes = {
            "space": (
                "Beyond the Stars",
                "A fictional journey through distant galaxies."
            ),
            "nature": (
                "The Living Forest",
                "A fictional exploration of a glowing forest."
            ),
            "future": (
                "City of Tomorrow",
                "A fictional journey through a futuristic city."
            ),
            "ocean": (
                "Ocean Memories",
                "A fictional adventure beneath the ocean."
            ),
        }

        title, description = themes[request.theme]

        dream = {
            "id": str(uuid4()),
            "title": title,
            "theme": request.theme,
            "description": description,
            "simulated": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        with closing(connect()) as conn:
            columns = "id, title, theme, description, simulated, created_at"
            values = "%(id)s, %(title)s, %(theme)s, %(description)s, %(simulated)s, %(created_at)s" if database_url else ":id, :title, :theme, :description, :simulated, :created_at"
            conn.execute(f"INSERT INTO dreams ({columns}) VALUES ({values})", dream)
            conn.commit()

        return dream

    production_demo = production and os.getenv("TRACENOVA_PRODUCTION_DEMO") == "1"
    if (demo_enabled and not production) or production_demo:
        @app.post("/api/v1/demo/sql-error", include_in_schema=False)
        def demo_sql_error(request: Request):
            # Controlled CHECK violation; no committed row.
            if production:
                token = os.getenv("TRACENOVA_ADMIN_TOKEN", "")
                if not token or not hmac.compare_digest(request.headers.get("authorization", "").encode(), ("Bearer " + token).encode()):
                    raise HTTPException(status_code=401, detail="Unauthorized")
            elif not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
                raise HTTPException(status_code=404, detail="Not found")
            with closing(connect()) as conn:
                with conn:
                    conn.execute(
                        "INSERT INTO dreams (id,title,theme,description,simulated,created_at) " +
                        ("VALUES (%s,%s,%s,%s,%s,%s)" if database_url else "VALUES (?,?,?,?,?,?)"),
                        (str(uuid4()), "TraceNova demo", "space", "Controlled test", 0,
                         datetime.now(timezone.utc).isoformat()),
                    )
            return {"status": "unexpected_success"}

    from backend.app.api.monitoring import router as monitoring_router
    app.include_router(monitoring_router)

    return app


app = create_app()
