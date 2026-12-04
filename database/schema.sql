PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dreams (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    theme TEXT NOT NULL,
    description TEXT NOT NULL,
    simulated INTEGER NOT NULL DEFAULT 1
        CHECK (simulated = 1),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dreams_created_at
ON dreams(created_at);