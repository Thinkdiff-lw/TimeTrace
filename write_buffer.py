"""One recorder per database. Publish absolute positions, never additive writes."""
from pathlib import Path
import sqlite3
import threading
import time
from contextlib import closing

_lock = threading.RLock()
_pending = {}
_status = {}


def path_of(db):
    return db.execute("PRAGMA database_list").fetchone()[2]


def position(db):
    # Copy one immutable position without waiting for a writer holding a DB lock.
    return _pending.get(path_of(db))


def stage(db, source, start, end, active, previous):
    path = path_of(db)
    old = _pending.get(path)
    if old and old[0] != source:
        flush(db)
    confirmed = old[4] if old and old[0] == source else previous
    _pending[path] = (source, start, end, active, confirmed)
    return end - confirmed


def flush(db, retry=True):
    path = path_of(db)
    with _lock:
        item = _pending.get(path)
        if not item:
            return
        source, start, end, active, _ = item
        status = _status.get(path)
        while True:
            try:
                with db:
                    db.execute("UPDATE activity SET end_ts=?,active_ms=? WHERE id=? AND start_ts=? AND end_ts<=?",
                               (end,active,source,start,end))
                if _pending.get(path) == item:
                    _pending.pop(path,None)
                if status is not None:
                    status.update(write_error='',confirmed_end=end)
                return
            except sqlite3.OperationalError as exc:
                if status is not None:
                    status.update(write_error='写入失败，等待重试',health='error',error='写入失败，等待重试')
                if not retry or not any(k in str(exc).lower() for k in ('busy','locked')):
                    raise
                time.sleep(.1)


def suspend_flush():
    for path in list(_pending):
        try:
            with closing(sqlite3.connect(Path(path).as_uri()+'?mode=rw',uri=True,timeout=.4)) as db:
                flush(db,retry=False)
        except sqlite3.Error:
            # Recorder retains the pending absolute position for the next cycle.
            pass


def attach(db,status):
    path=path_of(db)
    _status[path]=status
    flush(db)


def detach(db):
    try:
        flush(db)
    finally:
        _status.pop(path_of(db),None)
        db.close()
