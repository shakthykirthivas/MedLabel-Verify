"""A small cache kept in the SQLite database file, so results of the paid services (LlamaParse, Gemini)
survive a restart of the server. The same file (same label, same tier) is never paid for twice.

Never raises: if the database cannot be used, callers simply behave as if nothing was cached.
Note: on Render's free plan the disk is wiped when the service restarts or is redeployed, so there the
saved copies last only as long as the running instance; on your own computer they last for good.
"""
import json
import logging
import sqlite3
import time

import database

logger = logging.getLogger(__name__)

MAX_ROWS = 500
MAX_AGE_SECONDS = 30 * 24 * 3600


def _connect():
    con = sqlite3.connect(database.DB_PATH, timeout=5)     # DB_PATH read at call time (tests point it elsewhere)
    con.execute("CREATE TABLE IF NOT EXISTS ai_cache ("
                "namespace TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, created REAL NOT NULL, "
                "PRIMARY KEY (namespace, key))")
    return con


def get(namespace: str, key: str):
    """The saved value, or None."""
    try:
        con = _connect()
        try:
            row = con.execute("SELECT value, created FROM ai_cache WHERE namespace=? AND key=?",
                              (namespace, key)).fetchone()
        finally:
            con.close()
        if not row or time.time() - row[1] > MAX_AGE_SECONDS:
            return None
        return json.loads(row[0])
    except Exception as exc:                                # noqa: BLE001 - a cache must never break a scan
        logger.warning("Saved cache read failed: %s", exc)
        return None


def put(namespace: str, key: str, value) -> None:
    """Save a JSON-friendly value; keeps only the newest MAX_ROWS rows."""
    try:
        text = json.dumps(value, ensure_ascii=False)
        con = _connect()
        try:
            with con:
                con.execute("INSERT OR REPLACE INTO ai_cache (namespace, key, value, created) VALUES (?,?,?,?)",
                            (namespace, key, text, time.time()))
                con.execute("DELETE FROM ai_cache WHERE rowid NOT IN "
                            "(SELECT rowid FROM ai_cache ORDER BY created DESC LIMIT ?)", (MAX_ROWS,))
        finally:
            con.close()
    except Exception as exc:                                # noqa: BLE001
        logger.warning("Saved cache write failed: %s", exc)


def clear() -> None:
    try:
        con = _connect()
        try:
            with con:
                con.execute("DELETE FROM ai_cache")
        finally:
            con.close()
    except Exception as exc:                                # noqa: BLE001
        logger.warning("Saved cache clear failed: %s", exc)