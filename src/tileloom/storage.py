"""SQLite writer guard and ordered physical slot storage."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


SCHEMA = '''
CREATE TABLE IF NOT EXISTS strips (
    strip TEXT PRIMARY KEY,
    station TEXT NOT NULL,
    tile_count INTEGER NOT NULL CHECK(tile_count > 0),
    tile_bytes INTEGER NOT NULL CHECK(tile_bytes > 0),
    initial_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cache (
    strip TEXT NOT NULL REFERENCES strips(strip),
    slot INTEGER NOT NULL CHECK(slot >= 0),
    data BLOB NOT NULL,
    PRIMARY KEY(strip,slot)
);
CREATE TABLE IF NOT EXISTS versions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    strip TEXT NOT NULL REFERENCES strips(strip),
    generation INTEGER NOT NULL,
    action TEXT NOT NULL,
    source TEXT NOT NULL,
    digest TEXT NOT NULL,
    slots TEXT NOT NULL,
    request_digest TEXT NOT NULL DEFAULT '',
    UNIQUE(strip,generation),
    UNIQUE(strip,action,source)
);
CREATE TABLE IF NOT EXISTS runs (
    strip TEXT NOT NULL REFERENCES strips(strip),
    run TEXT NOT NULL,
    sensor TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('open','sealed')),
    receipt TEXT,
    PRIMARY KEY(strip,run)
);
CREATE TABLE IF NOT EXISTS uploads (
    strip TEXT NOT NULL,
    run TEXT NOT NULL,
    batch TEXT NOT NULL,
    digest TEXT NOT NULL,
    items INTEGER NOT NULL,
    PRIMARY KEY(strip,run,batch),
    FOREIGN KEY(strip,run) REFERENCES runs(strip,run)
);
CREATE TABLE IF NOT EXISTS readings (
    strip TEXT NOT NULL,
    run TEXT NOT NULL,
    slot INTEGER NOT NULL,
    flags TEXT NOT NULL,
    score INTEGER NOT NULL,
    batch TEXT NOT NULL,
    PRIMARY KEY(strip,run,slot,flags),
    FOREIGN KEY(strip,run,batch) REFERENCES uploads(strip,run,batch),
    FOREIGN KEY(strip,slot) REFERENCES cache(strip,slot)
);
CREATE TABLE IF NOT EXISTS marks (
    strip TEXT NOT NULL,
    run TEXT NOT NULL,
    slot INTEGER NOT NULL,
    replacement BLOB NOT NULL,
    note TEXT NOT NULL,
    PRIMARY KEY(strip,run,slot),
    FOREIGN KEY(strip,run) REFERENCES runs(strip,run),
    FOREIGN KEY(strip,slot) REFERENCES cache(strip,slot)
);
CREATE TABLE IF NOT EXISTS staging (
    strip TEXT NOT NULL REFERENCES strips(strip),
    work TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    packet TEXT NOT NULL,
    PRIMARY KEY(strip,work)
);
CREATE TABLE IF NOT EXISTS receipt (
    strip TEXT NOT NULL,
    work TEXT NOT NULL,
    report TEXT NOT NULL,
    PRIMARY KEY(strip,work),
    FOREIGN KEY(strip,work) REFERENCES staging(strip,work)
);
'''


class CacheDesk:
    def __init__(self, database):
        self.database = Path(database)
        db = self.open()
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')
        finally:
            db.close()

    def open(self):
        db = sqlite3.connect(self.database, isolation_level=None, timeout=6)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    @contextmanager
    def connect(self, write=False):
        db = self.open()
        try:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()
