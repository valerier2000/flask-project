import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
INSTANCE_DIR = BASE_DIR / "instance"
DB_PATH = INSTANCE_DIR / "app.sqlite"

SCHEMA = '''
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    theme TEXT NOT NULL DEFAULT 'classic',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wages_pl (
    year INTEGER PRIMARY KEY,
    value REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS wages_voiv (
    year INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    unit_name TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (year, unit_id)
);
'''

def main():
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    print(f"OK: DB initialized at: {DB_PATH}")

if __name__ == "__main__":
    main()
